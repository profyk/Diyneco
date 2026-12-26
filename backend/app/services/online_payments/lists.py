"""What staff see of online payments and refunds (D121)."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.db.session import TenantContext, UnitOfWork
from app.models.customers import Customer
from app.models.online_payments import GuestPayment, GuestRefund
from app.models.rates import Booking, BookingPaymentAttempt
from app.models.tenancy import User
from app.payments import registry
from app.services.online_payments import refunds
from app.services.pricing import money


async def payments(
    uow: UnitOfWork,
    ctx: TenantContext,
    *,
    status: str | None,
    purpose: str | None,
    after: list[Any] | None,
    limit: int,
) -> list[tuple[GuestPayment, dict[str, Any]]]:
    s = uow.session
    q = (
        select(GuestPayment, Customer.name)
        .join(Customer, Customer.id == GuestPayment.customer_id)
        .where(GuestPayment.hotel_id == ctx.hotel_id)
    )
    if status is not None:
        q = q.where(GuestPayment.status == status)
    if purpose is not None:
        q = q.where(GuestPayment.purpose == purpose)
    if after is not None:
        q = q.where(GuestPayment.id < uuid.UUID(str(after[0])))
    rows = (await s.execute(q.order_by(GuestPayment.id.desc()).limit(limit + 1))).all()
    return [(p, await _payment(s, ctx, p, name)) for p, name in rows]


async def _payment(s: AsyncSession, ctx: TenantContext, p: GuestPayment, guest: str) -> dict[str, Any]:
    keep = ("id", "purpose", "stay_id", "check_id", "reference", "provider_ref", "status", "test_mode")
    return {
        **{k: getattr(p, k) for k in keep},
        "guest": guest,
        "provider": registry.get(p.provider).label,
        "amount": money(p.amount_minor, p.currency),
        "tip": money(p.tip_minor, p.currency),
        "applied": money(p.applied_minor, p.currency),
        "tip_applied": money(p.tip_applied_minor, p.currency),
        "refundable": money(await refunds.left(s, ctx, p), p.currency),
        "created_at": p.created_at,
        "settled_at": p.settled_at,
    }


async def refund_list(
    uow: UnitOfWork, ctx: TenantContext, *, refund_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    """The newest 200, those that need a person first."""
    asked, decided = aliased(User), aliased(User)
    first = case((GuestRefund.status == "failed", 0), (GuestRefund.status == "requested", 1), else_=2)
    q = (
        select(GuestRefund, GuestPayment, BookingPaymentAttempt.test_mode, Booking.reference, asked.name)
        .add_columns(decided.name)
        .outerjoin(GuestPayment, GuestPayment.id == GuestRefund.guest_payment_id)
        .outerjoin(BookingPaymentAttempt, BookingPaymentAttempt.id == GuestRefund.booking_attempt_id)
        .outerjoin(Booking, Booking.id == BookingPaymentAttempt.booking_id)
        .outerjoin(asked, asked.id == GuestRefund.requested_by)
        .outerjoin(decided, decided.id == GuestRefund.decided_by)
        .where(GuestRefund.hotel_id == ctx.hotel_id)
    )
    if refund_id is not None:
        q = q.where(GuestRefund.id == refund_id)
    rows = (await uow.session.execute(q.order_by(first, GuestRefund.id.desc()).limit(200))).all()
    return [
        {
            "id": r.id,
            "payment_id": r.guest_payment_id,
            "purpose": p.purpose if p else "booking",
            "reference": p.reference if p else booking,
            "kind": r.kind,
            "amount": money(r.amount_minor, r.currency),
            "reason": r.reason,
            "status": r.status,
            "problem": r.problem,
            "test_mode": p.test_mode if p else bool(booking_test),
            "requested_by": asked_by,
            "asked_by_me": r.requested_by is not None and r.requested_by == ctx.actor_id,
            "decided_by": decided_by,
            "created_at": r.created_at,
            "settled_at": r.settled_at,
        }
        for r, p, booking_test, booking, asked_by, decided_by in rows
    ]
