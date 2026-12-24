"""Money going back to a guest (D121).

Three reasons: a payment the bill no longer needed and a cancelled booking (both decided by
rule, sent without asking), and a refund staff decide on, which one person asks for and another
approves. The worker sends each to the provider under a fixed key, so trying again after a lost
answer can never pay twice. Only a refund the provider itself rejected gets a new key.
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing.folio import FolioLedger, Line, business_date
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import Payment
from app.models.online_payments import GuestPayment, GuestRefund
from app.models.rates import BookingPaymentAttempt
from app.realtime.outbox import emit, hotel_channel
from app.repositories.hotels import HotelRepository
from app.repositories.stays import StayRepository
from app.services.online_payments import connections
from app.services.online_payments.connections import Deps
from app.services.pricing import money
from app.services.restaurant import takings

log = logging.getLogger("diyneco.online_payments")
GIVE_UP_AFTER = 12  # tries without any answer; then a person has to look


async def queue(s: AsyncSession, ctx: TenantContext, *, status: str = "queued", **values: Any) -> GuestRefund:
    return (
        await s.execute(
            insert(GuestRefund).values(hotel_id=ctx.hotel_id, status=status, **values).returning(GuestRefund)
        )
    ).scalar_one()


async def get(
    s: AsyncSession, ctx: TenantContext, refund_id: uuid.UUID, *, lock: bool = False
) -> GuestRefund:
    q = select(GuestRefund).where(GuestRefund.hotel_id == ctx.hotel_id, GuestRefund.id == refund_id)
    r = (await s.execute(q.with_for_update() if lock else q)).scalar_one_or_none()
    if r is None:
        raise AppError("NOT_FOUND")
    return r


async def _set(s: AsyncSession, ctx: TenantContext, refund_id: uuid.UUID, **values: Any) -> None:
    await s.execute(
        update(GuestRefund)
        .where(GuestRefund.hotel_id == ctx.hotel_id, GuestRefund.id == refund_id)
        .values(**values)
    )


# --- Staff ----------------------------------------------------------------------------------


async def _payment(s: AsyncSession, ctx: TenantContext, payment_id: uuid.UUID) -> GuestPayment:
    p = (
        await s.execute(
            select(GuestPayment)
            .where(GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == payment_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if p is None:
        raise AppError("NOT_FOUND")
    return p


async def left(s: AsyncSession, ctx: TenantContext, p: GuestPayment) -> int:
    """What staff can still give back: the whole payment of a restaurant bill (its tip and
    service go back too), any part of what went on a stay's bill."""
    asked = (
        await s.execute(
            select(func.coalesce(func.sum(GuestRefund.amount_minor), 0)).where(
                GuestRefund.hotel_id == ctx.hotel_id,
                GuestRefund.guest_payment_id == p.id,
                GuestRefund.kind == "staff",
                GuestRefund.status != "declined",
            )
        )
    ).scalar_one()
    whole = p.applied_minor + (p.tip_applied_minor if p.purpose == "restaurant" else 0)
    return max(0, whole - int(asked)) if p.status == "succeeded" else 0


async def request(
    uow: UnitOfWork, ctx: TenantContext, payment_id: uuid.UUID, body: dict[str, Any]
) -> GuestRefund:
    s = uow.session
    p = await _payment(s, ctx, payment_id)
    limit = await left(s, ctx, p)
    amount = body["amount"]
    if amount is not None and amount["currency"] != p.currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the payment's currency.")
    minor = limit if amount is None else int(amount["amount_minor"])
    if limit == 0:
        raise AppError("INVALID_TRANSITION", "There is nothing left to refund on this payment.")
    if not 0 < minor <= limit:
        raise AppError("AMOUNT_INVALID", "Enter an amount up to what was paid and not yet refunded.")
    if p.purpose == "restaurant" and minor != limit:
        raise AppError(
            "AMOUNT_INVALID",
            "A restaurant payment is refunded whole. The bill then opens again, so you can correct it.",
        )
    r = await queue(
        s, ctx, status="requested", connection_id=p.connection_id, guest_payment_id=p.id, kind="staff",
        amount_minor=minor, currency=p.currency, reason=body["reason"], requested_by=ctx.actor_id,
    )  # fmt: skip
    await write_audit(
        s, ctx, "online_refund.requested", "guest_refund", r.id, reason=body["reason"],
        new_value={"payment_id": str(p.id), "amount_minor": minor},
    )  # fmt: skip
    return r


async def decide(uow: UnitOfWork, ctx: TenantContext, refund_id: uuid.UUID, approve: bool) -> GuestRefund:
    s = uow.session
    r = await get(s, ctx, refund_id, lock=True)
    if r.status != "requested":
        raise AppError("INVALID_TRANSITION", "This refund was already decided.")
    if r.requested_by == ctx.actor_id:
        raise AppError("SELF_APPROVAL", "Someone else has to approve a refund you asked for.")
    if approve and r.guest_payment_id is not None:
        p = await _payment(s, ctx, r.guest_payment_id)
        if p.stay_id is not None:
            await _off_stay(s, ctx, p, p.stay_id, r)
        else:
            await takings.undo_online(uow, ctx, p, r.reason)
    await _set(
        s, ctx, r.id, status="queued" if approve else "declined", decided_by=ctx.actor_id,
        next_try_at=datetime.now(UTC), settled_at=None if approve else datetime.now(UTC),
    )  # fmt: skip
    await write_audit(
        s, ctx, "online_refund.approved" if approve else "online_refund.declined", "guest_refund", r.id
    )
    await s.refresh(r)
    return r


async def _off_stay(
    s: AsyncSession, ctx: TenantContext, p: GuestPayment, stay_id: uuid.UUID, r: GuestRefund
) -> None:
    """The bill shows the money leaving, so its balance stays true."""
    await StayRepository(s, ctx).stay(stay_id, for_update=True)
    ledger = FolioLedger(s, ctx)
    folio = await ledger.folio_for_stay(stay_id)
    if folio is None or folio.status != "open":
        raise AppError(
            "INVALID_TRANSITION",
            "This bill is closed. Issue a credit note first; that opens it again for the refund.",
        )
    payment_id = (
        await s.execute(
            select(Payment.id).where(Payment.hotel_id == ctx.hotel_id, Payment.idempotency_key == p.id)
        )
    ).scalar_one()
    settings = await HotelRepository(s, ctx).get_settings()
    on = business_date(settings.timezone if settings else "Africa/Johannesburg")
    await ledger.post(
        folio,
        [Line("payment", "Online payment refunded", r.amount_minor, 1, 0, 0, on, payment_id=payment_id)],
        entry_type="payment",
    )


async def retry(uow: UnitOfWork, ctx: TenantContext, refund_id: uuid.UUID) -> GuestRefund:
    s = uow.session
    r = await get(s, ctx, refund_id, lock=True)
    if r.status != "failed":
        raise AppError("INVALID_TRANSITION", "Only a failed refund can be sent again.")
    # A new key only if the provider had it and rejected it; otherwise the first may have worked.
    rejected = r.provider_ref is not None
    await _set(
        s, ctx, r.id, status="queued", tries=0, problem=None, provider_ref=None, settled_at=None,
        round=r.round + (1 if rejected else 0), next_try_at=datetime.now(UTC),
    )  # fmt: skip
    await write_audit(s, ctx, "online_refund.retried", "guest_refund", r.id)
    await s.refresh(r)
    return r


# --- The worker -----------------------------------------------------------------------------


async def advance(st: Deps, uow: UnitOfWork, ctx: TenantContext, refund_id: uuid.UUID) -> None:
    """Sends a queued refund, or asks how a sent one is doing."""
    s = uow.session
    r = await get(s, ctx, refund_id, lock=True)
    if r.status not in ("queued", "sent"):
        return
    now = datetime.now(UTC)
    ref = await _payment_ref(s, ctx, r)
    try:
        provider = await connections.provider_for(st, await connections.by_id(s, ctx, r.connection_id))
        if r.status == "queued" or r.provider_ref is None:
            sent = await provider.refund(
                refund_key=f"{r.id}-{r.round}",
                payment_ref=ref,
                amount_minor=r.amount_minor,
                currency=r.currency,
                reference="Refund " + str(r.id)[-8:],
            )
            await _set(
                s, ctx, r.id, status="sent", provider_ref=sent, tries=0, problem=None,
                next_try_at=now + timedelta(seconds=30),
            )  # fmt: skip
            return
        answer = await provider.refund_status(r.provider_ref)
    except AppError as exc:
        tries = r.tries + 1
        log.warning("refund %s not answered: %s", r.id, (exc.details or {}).get("problem", exc.code))
        if r.status == "queued" and tries >= GIVE_UP_AFTER:
            await _failed(s, ctx, r, "The payment provider did not accept the refund.")
        else:
            wait = timedelta(seconds=min(3600, 30 * 2 ** min(tries, 7)))
            await _set(s, ctx, r.id, tries=tries, problem=exc.message[:300], next_try_at=now + wait)
        return
    if answer.status == "succeeded":
        await _set(s, ctx, r.id, status="succeeded", problem=None, settled_at=now)
        await write_audit(s, ctx, "online_refund.paid", "guest_refund", r.id)
    elif answer.status == "failed":
        await _failed(
            s, ctx, r, f"The provider rejected the refund: {(answer.reason or '').replace('_', ' ')}"
        )
    else:
        wait = min(max((now - r.created_at) / 6, timedelta(seconds=30)), timedelta(hours=1))
        await _set(s, ctx, r.id, problem=answer.reason, next_try_at=now + wait)


async def _payment_ref(s: AsyncSession, ctx: TenantContext, r: GuestRefund) -> str:
    q = (
        select(GuestPayment.provider_ref).where(
            GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == r.guest_payment_id
        )
        if r.guest_payment_id is not None
        else select(BookingPaymentAttempt.provider_ref).where(
            BookingPaymentAttempt.hotel_id == ctx.hotel_id, BookingPaymentAttempt.id == r.booking_attempt_id
        )
    )
    return str((await s.execute(q)).scalar_one())


async def _failed(s: AsyncSession, ctx: TenantContext, r: GuestRefund, problem: str) -> None:
    await _set(s, ctx, r.id, status="failed", problem=problem[:300], settled_at=datetime.now(UTC))
    await write_audit(s, ctx, "online_refund.failed", "guest_refund", r.id, new_value={"problem": problem})
    await emit(
        s,
        ctx,
        "ONLINE_REFUND_FAILED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"refund_id": str(r.id), "amount": money(r.amount_minor, r.currency)},
    )
