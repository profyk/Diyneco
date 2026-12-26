"""Writing a confirmed payment on the bill (D121).

Called with the provider's own answer only, by whoever hears it first: the guest coming back,
the provider's notice, or the worker. The payment's row is locked and settles once. The bill
takes what it still needs; money it no longer needs (someone paid at the desk meanwhile, or the
bill is closed) goes back to the guest in full, never kept and never turned into a tip.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing.folio import FolioLedger, Line, business_date
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import Payment, PaymentAllocation, Tip
from app.models.online_payments import GuestPayment
from app.payments.base import ProviderStatus
from app.realtime.outbox import emit, hotel_channel
from app.repositories.hotels import HotelRepository
from app.repositories.stays import StayRepository
from app.services.online_payments import connections, refunds
from app.services.online_payments.connections import Deps
from app.services.restaurant import takings

__all__ = ["ProviderStatus", "apply", "next_check", "refresh"]


def next_check(created_at: datetime, now: datetime) -> datetime:
    """Often at first, then less: guests pay within minutes or not at all."""
    wait = (now - created_at) / 6
    return now + max(timedelta(seconds=20), min(wait, timedelta(minutes=15)))


async def refresh(st: Deps, uow: UnitOfWork, ctx: TenantContext, p: GuestPayment) -> None:
    """Asks the provider and acts on the answer. A provider that cannot be reached changes
    nothing; the worker asks again."""
    if p.status != "pending" or p.provider_ref is None:
        return
    c = await connections.by_id(uow.session, ctx, p.connection_id)
    status = None
    try:
        status = await connections.payment_status(st, c, p.provider_ref, p.currency, p.created_at)
    except AppError as exc:
        await connections.note_problem(uow.session, ctx, c.id, exc.message[:300])
    if status is not None and status.status != "pending":
        await apply(uow, ctx, p.id, status)
        return
    await uow.session.execute(
        update(GuestPayment)
        .where(GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == p.id)
        .values(next_check_at=next_check(p.created_at, datetime.now(UTC)))
    )


async def apply(uow: UnitOfWork, ctx: TenantContext, payment_id: uuid.UUID, status: ProviderStatus) -> None:
    s = uow.session
    p = (
        await s.execute(
            select(GuestPayment)
            .where(GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == payment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if p.status != "pending" or status.status == "pending":
        return
    now = datetime.now(UTC)
    if status.status != "succeeded":
        await _close(s, ctx, p, status=status.status, settled_at=now)
        await write_audit(
            s, ctx, "online_payment.not_paid", "guest_payment", p.id, new_value={"status": status.status}
        )
        return
    # What the provider says was paid, which is what we asked for unless something is wrong there.
    received = p.amount_minor + p.tip_minor if status.amount_minor is None else status.amount_minor
    tip = min(p.tip_minor, max(0, received - p.amount_minor))
    await _close(s, ctx, p, status="succeeded", settled_at=now)
    if p.stay_id is not None:
        applied, tip = await _on_stay(uow, ctx, p, p.stay_id, received - tip, tip)
    else:
        applied, tip = await takings.record_online(uow, ctx, p, received - tip, tip)
    await _close(s, ctx, p, applied_minor=applied, tip_applied_minor=tip)
    back = received - applied - tip
    if back > 0:
        await refunds.queue(
            s, ctx, connection_id=p.connection_id, kind="not_needed", amount_minor=back, currency=p.currency,
            reason="The bill was already settled when this payment arrived.", guest_payment_id=p.id,
        )  # fmt: skip
    await write_audit(
        s, ctx, "online_payment.received", "guest_payment", p.id,
        new_value={
            "received_minor": received, "applied_minor": applied, "tip_minor": tip, "returned_minor": back,
            "provider": p.provider, "test": p.test_mode,
        },
    )  # fmt: skip
    await emit(
        s,
        ctx,
        "ONLINE_PAYMENT_RECEIVED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"payment_id": str(p.id), "purpose": p.purpose, "reference": p.reference},
    )


async def _close(s: AsyncSession, ctx: TenantContext, p: GuestPayment, **values: Any) -> None:
    await s.execute(
        update(GuestPayment)
        .where(GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == p.id)
        .values(**values)
    )


async def _on_stay(
    uow: UnitOfWork, ctx: TenantContext, p: GuestPayment, stay_id: uuid.UUID, amount: int, tip: int
) -> tuple[int, int]:
    """(part on the bill, tip) actually used."""
    s = uow.session
    stay = await StayRepository(s, ctx).stay(stay_id, for_update=True)
    ledger = FolioLedger(s, ctx)
    folio = await ledger.folio_for_stay(stay_id)
    if stay is None or folio is None or folio.status != "open":
        return 0, 0
    applied = min(amount, max(0, (await ledger.balance(folio.id))["balance"]))
    if applied == 0:
        return 0, 0
    settings = await HotelRepository(s, ctx).get_settings()
    on = business_date(settings.timezone if settings else "Africa/Johannesburg")
    payment_id = (
        await s.execute(
            insert(Payment)
            .values(
                hotel_id=ctx.hotel_id,
                folio_id=folio.id,
                method="gateway",
                status="paid",
                amount_due_minor=applied,
                amount_received_minor=applied + tip,
                tip_amount_minor=tip,
                currency=p.currency,
                provider=p.provider,
                provider_reference=p.reference,
                external_transaction_id=p.provider_ref,
                idempotency_key=p.id,  # the database refuses the same payment twice
            )
            .returning(Payment.id)
        )
    ).scalar_one()

    def line(category: str, description: str, minor: int) -> Line:
        return Line(category, description, minor, 1, 0, 0, on, payment_id=payment_id)

    test = " (test)" if p.test_mode else ""
    entry = (
        await ledger.post(folio, [line("payment", f"Paid online{test}", -applied)], entry_type="payment")
    )[0]
    await s.execute(
        insert(PaymentAllocation).values(
            hotel_id=ctx.hotel_id, payment_id=payment_id, folio_entry_id=entry.id, amount_minor=applied
        )
    )
    if tip:
        tip_entry = (
            await ledger.post(folio, [line("tip", f"Tip, paid online{test}", tip)], entry_type="tip")
        )[0]
        # For the whole team: nobody is named, and the guest chose it themselves.
        await s.execute(
            insert(Tip).values(
                hotel_id=ctx.hotel_id, payment_id=payment_id, folio_entry_id=tip_entry.id, amount_minor=tip
            )
        )
        await StayRepository(s, ctx).update_stay(stay.id, {"tip_offer_minor": None})
    room = hotel_channel(ctx.hotel_id, f"room:{stay.room_id}")
    data = {"payment_id": str(payment_id), "stay_id": str(stay.id), "order_id": None}
    await emit(s, ctx, "PAYMENT_UPDATED", [room, hotel_channel(ctx.hotel_id, "ops")], data)
    await emit(s, ctx, "FOLIO_UPDATED", [room], {"stay_id": str(stay.id)})
    return applied, tip
