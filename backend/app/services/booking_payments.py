"""Online payment of marketplace bookings (E5, D111).

A traveller who pays online gets a held booking (the room is kept for 15 minutes) and a
checkout from the provider adapter (app.billing.providers). The booking is confirmed only when
the payment is settled on the server: from the provider's own status or signed webhook, or in
test mode from the clearly labelled sandbox page. Never from a browser redirect.

If a payment succeeds after the hold ran out, the room may already be someone else's: the money
is recorded and refunded at once (late_payment) and the traveller is told; Diyneco never
oversells to keep a late payment. Cancelling a paid booking refunds what was paid minus the fee
the frozen policy allows.

Money goes straight to the property's own provider account (D121), never through Diyneco. A
property without a connected account takes no online bookings in production; elsewhere the
clearly labelled test page stands in for one.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.providers import SandboxProvider
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork
from app.models.online_payments import PaymentConnection
from app.models.rates import Booking, BookingMoney, BookingPaymentAttempt
from app.models.tenancy import Hotel
from app.payments.base import CheckoutRequest
from app.services.online_payments import connections, refunds
from app.services.online_payments.connections import Deps
from app.services.rooms import money


def sandbox_allowed(st: Deps) -> bool:
    return st.settings.app_env != "production"


async def account(st: Deps, s: AsyncSession, ctx: TenantContext, currency: str) -> PaymentConnection | None:
    return await connections.usable(st, s, ctx, "bookings", currency)


async def start(
    st: AppState, s: AsyncSession, ctx: TenantContext, b: Booking, return_url: str
) -> dict[str, Any]:
    own = await account(st, s, ctx, b.currency)
    if own is not None:
        return await _start_own(st, s, ctx, b, own)
    if not sandbox_allowed(st):
        raise AppError(
            "INVALID_TRANSITION", "This property takes payment on arrival. Choose to pay at the property."
        )
    provider = SandboxProvider()
    attempt = (
        await s.execute(
            insert(BookingPaymentAttempt)
            .values(
                hotel_id=ctx.hotel_id,
                booking_id=b.id,
                provider=provider.name,
                amount_minor=b.total_minor,
                currency=b.currency,
                test_mode=True,
            )
            .returning(BookingPaymentAttempt)
        )
    ).scalar_one()
    checkout = await provider.create_checkout(
        attempt_id=str(attempt.id),
        amount_minor=b.total_minor,
        currency=b.currency,
        reference=b.reference,
        return_url=return_url,
    )
    await s.execute(
        update(BookingPaymentAttempt)
        .where(BookingPaymentAttempt.id == attempt.id)
        .values(provider_ref=checkout.provider_ref)
    )
    return {"attempt_id": attempt.id, "checkout_url": checkout.url, "test_mode": True}


async def _start_own(
    st: Deps, s: AsyncSession, ctx: TenantContext, b: Booking, c: PaymentConnection
) -> dict[str, Any]:
    now = datetime.now(UTC)
    attempt = (
        await s.execute(
            insert(BookingPaymentAttempt)
            .values(
                hotel_id=ctx.hotel_id,
                booking_id=b.id,
                provider=c.provider,
                amount_minor=b.total_minor,
                currency=b.currency,
                test_mode=c.test_mode,
                connection_id=c.id,
                next_check_at=now + timedelta(seconds=20),
            )
            .returning(BookingPaymentAttempt)
        )
    ).scalar_one()
    name = (await s.execute(select(Hotel.name).where(Hotel.id == ctx.hotel_id))).scalar_one()
    site = connections.return_url(st).removesuffix("/pay/return")
    checkout = await (await connections.provider_for(st, c)).open_checkout(
        CheckoutRequest(
            payment_id=str(attempt.id),
            amount_minor=b.total_minor,
            currency=b.currency,
            payer_reference="".join(ch for ch in name if ch.isascii() and (ch.isalnum() or ch == " ")).strip()
            or "Diyneco",
            reference=b.reference,
            return_url=connections.return_url(st),
            expires_at=b.hold_expires_at or now + timedelta(minutes=15),
            methods=tuple(c.methods),
        )
    )
    # The test provider's own page for a booking already exists (D111).
    url = f"{site}/book/pay?ref={b.reference}&sandbox=1" if c.provider == "sandbox" else checkout.url
    await s.execute(
        update(BookingPaymentAttempt)
        .where(BookingPaymentAttempt.id == attempt.id)
        .values(provider_ref=checkout.provider_ref)
    )
    return {"attempt_id": attempt.id, "checkout_url": url, "test_mode": c.test_mode}


async def refresh(st: Deps, uow: UnitOfWork, ctx: TenantContext, attempt_id: uuid.UUID) -> str | None:
    """Asks the property's provider about a booking's payment and acts on the answer. Returns
    what happened to the payment, or None while it is still open."""
    from app.services import bookings  # noqa: PLC0415 - bookings imports this module

    s = uow.session
    a = (
        await s.execute(
            select(BookingPaymentAttempt).where(
                BookingPaymentAttempt.hotel_id == ctx.hotel_id, BookingPaymentAttempt.id == attempt_id
            )
        )
    ).scalar_one()
    if a.status != "pending" or a.connection_id is None or a.provider_ref is None:
        return None
    c = await connections.by_id(s, ctx, a.connection_id)
    status = None
    try:
        status = await connections.payment_status(st, c, a.provider_ref, a.currency, a.created_at)
    except AppError as exc:
        await connections.note_problem(s, ctx, c.id, exc.message[:300])
    if status is None or status.status == "pending":
        now = datetime.now(UTC)
        wait = min(max((now - a.created_at) / 6, timedelta(seconds=20)), timedelta(minutes=15))
        await s.execute(
            update(BookingPaymentAttempt)
            .where(BookingPaymentAttempt.id == a.id)
            .values(next_check_at=now + wait)
        )
        return None
    b = (
        await s.execute(
            select(Booking)
            .where(Booking.hotel_id == ctx.hotel_id, Booking.id == a.booking_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    result = await settle(st, s, ctx, b, status.status, attempt_id=a.id)
    if result == "confirmed":
        await bookings.confirm(st, uow, ctx, b.id, actor_kind="customer")
    elif result == "late_refunded" and b.status == "held":
        await bookings._expire(s, ctx, b)
    return result


async def open_attempt(s: AsyncSession, ctx: TenantContext, booking_id: uuid.UUID) -> uuid.UUID | None:
    """The booking's payment that is waiting for the property's provider, if there is one."""
    return (
        await s.execute(
            select(BookingPaymentAttempt.id)
            .where(
                BookingPaymentAttempt.hotel_id == ctx.hotel_id,
                BookingPaymentAttempt.booking_id == booking_id,
                BookingPaymentAttempt.status == "pending",
                BookingPaymentAttempt.connection_id.is_not(None),
                BookingPaymentAttempt.provider != "sandbox",
            )
            .limit(1)
        )
    ).scalar_one_or_none()


async def settle(
    st: Deps,
    s: AsyncSession,
    ctx: TenantContext,
    b: Booking,
    outcome: str,
    *,
    attempt_id: uuid.UUID | None = None,
) -> str:
    """Settles the booking's pending attempt: one the provider answered for (`attempt_id`), or
    on the test page the newest test attempt. Returns 'confirmed', 'late_refunded' or 'failed'.
    The caller confirms the booking for 'confirmed'."""
    if attempt_id is None and not sandbox_allowed(st):
        raise AppError("NOT_FOUND")
    which = (
        BookingPaymentAttempt.provider == "sandbox"
        if attempt_id is None
        else BookingPaymentAttempt.id == attempt_id
    )
    attempt = (
        await s.execute(
            select(BookingPaymentAttempt)
            .where(
                BookingPaymentAttempt.hotel_id == ctx.hotel_id,
                BookingPaymentAttempt.booking_id == b.id,
                BookingPaymentAttempt.status == "pending",
                which,
            )
            .order_by(BookingPaymentAttempt.created_at.desc())
            .limit(1)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if attempt is None:
        raise AppError("INVALID_TRANSITION", "There is no payment waiting for this booking.")
    now = datetime.now(UTC)
    if outcome != "succeeded":
        await s.execute(
            update(BookingPaymentAttempt)
            .where(BookingPaymentAttempt.id == attempt.id)
            .values(status="failed", settled_at=now)
        )
        return "failed"
    await s.execute(
        update(BookingPaymentAttempt)
        .where(BookingPaymentAttempt.id == attempt.id)
        .values(status="succeeded", settled_at=now)
    )
    await s.execute(
        insert(BookingMoney).values(
            hotel_id=ctx.hotel_id,
            booking_id=b.id,
            attempt_id=attempt.id,
            kind="payment",
            reason="booking",
            amount_minor=attempt.amount_minor,
            currency=attempt.currency,
            provider=attempt.provider,
            provider_ref=attempt.provider_ref,
            test_mode=attempt.test_mode,
        )
    )
    hold_over = b.status != "held" or (b.hold_expires_at is not None and b.hold_expires_at <= now)
    if hold_over:
        await s.execute(
            insert(BookingMoney).values(
                hotel_id=ctx.hotel_id,
                booking_id=b.id,
                attempt_id=None,
                kind="refund",
                reason="late_payment",
                amount_minor=attempt.amount_minor,
                currency=attempt.currency,
                provider=attempt.provider,
                provider_ref=f"rfd_{attempt.id}",
                test_mode=attempt.test_mode,
            )
        )
        await _send_back(s, ctx, attempt, attempt.amount_minor, "Paid after the room was released.")
        return "late_refunded"
    return "confirmed"


async def totals(s: AsyncSession, hotel_id: uuid.UUID, booking_id: uuid.UUID) -> tuple[int, int]:
    rows = (
        await s.execute(
            select(BookingMoney.kind, func.coalesce(func.sum(BookingMoney.amount_minor), 0))
            .where(BookingMoney.hotel_id == hotel_id, BookingMoney.booking_id == booking_id)
            .group_by(BookingMoney.kind)
        )
    ).all()
    by = {k: int(v) for k, v in rows}
    return by.get("payment", 0), by.get("refund", 0)


async def refund_on_cancel(
    s: AsyncSession, ctx: TenantContext, b: Booking, fee_minor: int, reason: str = "cancellation"
) -> int:
    """Refunds what was paid and not yet refunded, minus the policy fee. Returns the refund."""
    paid, refunded = await totals(s, ctx.hotel_id, b.id)
    due = max(0, paid - refunded - fee_minor)
    if due:
        provider = (
            await s.execute(
                select(BookingMoney.provider, BookingMoney.test_mode, BookingMoney.attempt_id)
                .where(
                    BookingMoney.hotel_id == ctx.hotel_id,
                    BookingMoney.booking_id == b.id,
                    BookingMoney.kind == "payment",
                )
                .limit(1)
            )
        ).one()
        await s.execute(
            insert(BookingMoney).values(
                hotel_id=ctx.hotel_id,
                booking_id=b.id,
                kind="refund",
                reason=reason,
                amount_minor=due,
                currency=b.currency,
                provider=provider[0],
                provider_ref=f"rfd_{uuid.uuid4()}",
                test_mode=provider[1],
            )
        )
        attempt = (
            await s.execute(
                select(BookingPaymentAttempt).where(
                    BookingPaymentAttempt.hotel_id == ctx.hotel_id, BookingPaymentAttempt.id == provider[2]
                )
            )
        ).scalar_one_or_none()
        if attempt is not None:
            await _send_back(s, ctx, attempt, due, f"Booking {b.reference}: {reason.replace('_', ' ')}.")
    return due


async def _send_back(
    s: AsyncSession, ctx: TenantContext, attempt: BookingPaymentAttempt, amount_minor: int, reason: str
) -> None:
    """The ledger row above says what is owed back; this makes the property's provider pay it."""
    if attempt.connection_id is not None:
        await refunds.queue(
            s, ctx, connection_id=attempt.connection_id, kind="booking", amount_minor=amount_minor,
            currency=attempt.currency, reason=reason, booking_attempt_id=attempt.id,
        )  # fmt: skip


async def summary(s: AsyncSession, hotel_id: uuid.UUID, b: Booking) -> dict[str, Any]:
    paid, refunded = await totals(s, hotel_id, b.id)
    return {"paid": money(paid, b.currency), "refunded": money(refunded, b.currency)}
