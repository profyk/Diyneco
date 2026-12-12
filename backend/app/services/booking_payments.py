"""Online payment of marketplace bookings (E5, D111).

A traveller who pays online gets a held booking (the room is kept for 15 minutes) and a
checkout from the provider adapter (app.billing.providers). The booking is confirmed only when
the payment is settled on the server: from the provider's own status or signed webhook, or in
test mode from the clearly labelled sandbox page. Never from a browser redirect.

If a payment succeeds after the hold ran out, the room may already be someone else's: the money
is recorded and refunded at once (late_payment) and the traveller is told; Diyneco never
oversells to keep a late payment. Cancelling a paid booking refunds what was paid minus the fee
the frozen policy allows.

Live collection of travellers' money is off until the owner decides who collects it
(compliance register 5.1): only the sandbox exists, and it is refused in production, so in
production online payment is simply unavailable and bookings are paid at the property.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.billing.providers import SandboxProvider
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext
from app.models.rates import Booking, BookingMoney, BookingPaymentAttempt
from app.services.rooms import money


def available(st: AppState) -> bool:
    return st.settings.app_env != "production"


async def start(
    st: AppState, s: AsyncSession, ctx: TenantContext, b: Booking, return_url: str
) -> dict[str, Any]:
    if not available(st):
        raise AppError(
            "INVALID_TRANSITION", "Online payment is not available yet. Choose to pay at the property."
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


async def settle(st: AppState, s: AsyncSession, ctx: TenantContext, b: Booking, outcome: str) -> str:
    """Sandbox only: settle the booking's pending attempt. Returns 'confirmed', 'late_refunded'
    or 'failed'. The caller confirms the booking for 'confirmed'."""
    if not available(st):
        raise AppError("NOT_FOUND")
    attempt = (
        await s.execute(
            select(BookingPaymentAttempt)
            .where(
                BookingPaymentAttempt.hotel_id == ctx.hotel_id,
                BookingPaymentAttempt.booking_id == b.id,
                BookingPaymentAttempt.status == "pending",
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
                select(BookingMoney.provider, BookingMoney.test_mode)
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
    return due


async def summary(s: AsyncSession, hotel_id: uuid.UUID, b: Booking) -> dict[str, Any]:
    paid, refunded = await totals(s, hotel_id, b.id)
    return {"paid": money(paid, b.currency), "refunded": money(refunded, b.currency)}
