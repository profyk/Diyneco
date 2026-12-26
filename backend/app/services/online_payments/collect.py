"""Opening a checkout for a stay's bill or a restaurant bill (D121).

The server works out what is owed; the guest may pay all of it or a part (friends splitting a
bill), and add a tip of their choice. The guest pays on the provider's page. Nothing is written
on the bill here: that happens in `settle`, once the provider confirms the payment.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing.folio import FolioLedger
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.domain import Stay
from app.models.online_payments import GuestPayment, GuestRefund, PaymentConnection
from app.models.restaurant import Check
from app.models.tenancy import Hotel
from app.payments import registry
from app.payments.base import CheckoutRequest
from app.repositories.rooms import RoomRepository
from app.services.online_payments import connections, settle
from app.services.online_payments.connections import Deps
from app.services.pricing import money
from app.services.restaurant import checks

LIFE = timedelta(minutes=30)


@dataclass(frozen=True)
class Bill:
    use: str  # stays or restaurant
    due_minor: int
    currency: str
    reference: str  # what the property sees on its statement
    stay_id: uuid.UUID | None = None
    check_id: uuid.UUID | None = None
    wait: str | None = None  # why it cannot be paid this minute


async def stay_bill(s: AsyncSession, ctx: TenantContext, stay: Stay) -> Bill:
    ledger = FolioLedger(s, ctx)
    folio = await ledger.folio_for_stay(stay.id)
    due = (await ledger.balance(folio.id))["balance"] if folio and folio.status == "open" else 0
    room = await RoomRepository(s, ctx).get(stay.room_id)
    return Bill("stays", max(0, due), stay.currency, f"Room {room.number if room else ''}", stay_id=stay.id)


async def check_bill(s: AsyncSession, ctx: TenantContext, c: Check) -> Bill:
    total, paid = await checks.owed(s, ctx, c.id)
    unsent = any(i.status == "new" for i in await checks.live_items(s, ctx, c.id))
    return Bill(
        "restaurant",
        max(0, total - paid) if c.status == "open" else 0,
        c.currency,
        f"Bill {c.number}",
        check_id=c.id,
        wait="Your waiter is still confirming your last order. Try again in a moment." if unsent else None,
    )


async def options(st: Deps, s: AsyncSession, ctx: TenantContext, bill: Bill) -> dict[str, Any]:
    """Whether and how this bill can be paid on the phone."""
    c = await connections.usable(st, s, ctx, bill.use, bill.currency)
    plugin = registry.get(c.provider) if c else None
    return {
        "available": c is not None,
        "provider": plugin.label if plugin else None,
        "methods": [m.label for m in plugin.methods if m.key in c.methods] if plugin and c else [],
        "test_mode": bool(c and c.test_mode),
        "due": money(bill.due_minor, bill.currency),
        "wait": bill.wait,
    }


def _minor(amount: dict[str, Any] | None, currency: str) -> int | None:
    if amount is None:
        return None
    if amount["currency"] != currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the bill's currency.")
    return int(amount["amount_minor"])


async def start(
    st: Deps, uow: UnitOfWork, ctx: TenantContext, customer_id: uuid.UUID, bill: Bill, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    c = await connections.usable(st, s, ctx, bill.use, bill.currency)
    if c is None:
        raise AppError("INVALID_TRANSITION", "This property does not take payments on the phone right now.")
    if bill.wait:
        raise AppError("OPEN_ORDERS", bill.wait)
    if bill.due_minor <= 0:
        raise AppError("INVALID_TRANSITION", "Nothing is owed on this bill.")
    amount = _minor(body.get("amount"), bill.currency)
    amount = bill.due_minor if amount is None else amount
    tip = _minor(body.get("tip"), bill.currency) or 0
    if not 0 < amount <= bill.due_minor:
        raise AppError(
            "AMOUNT_INVALID",
            "The bill has changed. Please check what is still owed.",
            details={"due": money(bill.due_minor, bill.currency)},
        )
    provider = await connections.provider_for(st, c)
    await _close_open_checkout(st, uow, ctx, c, customer_id, bill)
    now = datetime.now(UTC)
    p = (
        await s.execute(
            insert(GuestPayment)
            .values(
                hotel_id=ctx.hotel_id,
                connection_id=c.id,
                customer_id=customer_id,
                purpose="stay" if bill.stay_id else "restaurant",
                stay_id=bill.stay_id,
                check_id=bill.check_id,
                reference=bill.reference,
                provider=c.provider,
                amount_minor=amount,
                tip_minor=tip,
                currency=bill.currency,
                test_mode=c.test_mode,
                expires_at=now + LIFE,
                next_check_at=now + timedelta(seconds=20),
            )
            .returning(GuestPayment)
        )
    ).scalar_one()
    checkout = await provider.open_checkout(
        CheckoutRequest(
            payment_id=str(p.id),
            amount_minor=amount + tip,
            currency=bill.currency,
            payer_reference=await _hotel_name(s, ctx),
            reference=bill.reference,
            return_url=connections.return_url(st),
            expires_at=p.expires_at,
            methods=tuple(c.methods),
        )
    )
    await s.execute(
        update(GuestPayment)
        .where(GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == p.id)
        .values(provider_ref=checkout.provider_ref, checkout_url=checkout.url)
    )
    await write_audit(
        s, ctx, "online_payment.started", "guest_payment", p.id,
        new_value={"amount_minor": amount, "tip_minor": tip, "provider": c.provider, "test": c.test_mode},
    )  # fmt: skip
    await s.refresh(p)
    return await payload(s, ctx, p)


async def _hotel_name(s: AsyncSession, ctx: TenantContext) -> str:
    """For the guest's bank statement: letters, digits and spaces only."""
    name = (await s.execute(select(Hotel.name).where(Hotel.id == ctx.hotel_id))).scalar_one()
    return "".join(ch for ch in name if ch.isascii() and (ch.isalnum() or ch == " ")).strip() or "Diyneco"


async def _close_open_checkout(
    st: Deps, uow: UnitOfWork, ctx: TenantContext, c: PaymentConnection, customer_id: uuid.UUID, bill: Bill
) -> None:
    """One open checkout per guest and bill, so nobody pays the same bill twice from two pages."""
    s = uow.session
    column = GuestPayment.stay_id if bill.stay_id else GuestPayment.check_id
    old = (
        await s.execute(
            select(GuestPayment).where(
                GuestPayment.hotel_id == ctx.hotel_id,
                GuestPayment.customer_id == customer_id,
                column == (bill.stay_id or bill.check_id),
                GuestPayment.status == "pending",
            )
        )
    ).scalars().all()  # fmt: skip
    provider = await connections.provider_for(st, c)
    for p in old:
        if p.provider_ref is None or p.connection_id != c.id:
            continue
        status = await provider.fetch_status(p.provider_ref, p.currency)
        if status.status == "pending":
            await provider.cancel(p.provider_ref)
            await s.execute(
                update(GuestPayment)
                .where(GuestPayment.hotel_id == ctx.hotel_id, GuestPayment.id == p.id)
                .values(status="cancelled", settled_at=datetime.now(UTC))
            )
        else:
            await settle.apply(uow, ctx, p.id, status)
            if status.status == "succeeded":
                raise AppError(
                    "INVALID_TRANSITION", "Your last payment has just arrived. Please check the bill again."
                )


async def payload(s: AsyncSession, ctx: TenantContext, p: GuestPayment) -> dict[str, Any]:
    returned = [
        r
        for r in (
            await s.execute(
                select(GuestRefund.amount_minor, GuestRefund.status).where(
                    GuestRefund.hotel_id == ctx.hotel_id, GuestRefund.guest_payment_id == p.id
                )
            )
        ).all()
        if r.status not in ("requested", "declined")
    ]
    hotel = (await s.execute(select(Hotel.name).where(Hotel.id == ctx.hotel_id))).scalar_one()
    return {
        "id": p.id,
        "purpose": p.purpose,
        "property": hotel,
        "reference": p.reference,
        "status": p.status,
        "amount": money(p.amount_minor, p.currency),
        "tip": money(p.tip_minor, p.currency),
        "total": money(p.amount_minor + p.tip_minor, p.currency),
        "applied": money(p.applied_minor + p.tip_applied_minor, p.currency),
        "refunded": money(sum(r.amount_minor for r in returned), p.currency),
        "test_mode": p.test_mode,
        "sandbox": p.provider == "sandbox",
        "provider": registry.get(p.provider).label,
        "checkout_url": p.checkout_url if p.status == "pending" else None,
        "created_at": p.created_at,
        "settled_at": p.settled_at,
    }


async def enter(
    uow: UnitOfWork, customer_id: uuid.UUID, payment_id: uuid.UUID
) -> tuple[TenantContext, GuestPayment]:
    """Opens the property of one of the customer's own payments; any other is not found."""
    s = uow.session
    hotel_id = (
        await s.execute(text("SELECT app.guest_payment_hotel(:p, :c)"), {"p": payment_id, "c": customer_id})
    ).scalar_one()
    if hotel_id is None:
        raise AppError("NOT_FOUND")
    ctx = TenantContext(
        hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label=f"traveller:{customer_id}"
    )
    await set_tenant(s, hotel_id)
    p = (
        await s.execute(
            select(GuestPayment).where(GuestPayment.hotel_id == hotel_id, GuestPayment.id == payment_id)
        )
    ).scalar_one()
    return ctx, p


async def mine(st: Deps, uow: UnitOfWork, customer_id: uuid.UUID, payment_id: uuid.UUID) -> dict[str, Any]:
    """The payment as the provider sees it now. Coming back from its page proves nothing."""
    ctx, p = await enter(uow, customer_id, payment_id)
    if p.status == "pending":
        await settle.refresh(st, uow, ctx, p)
        await uow.session.refresh(p)
    return await payload(uow.session, ctx, p)


async def sandbox_outcome(
    st: Deps, uow: UnitOfWork, customer_id: uuid.UUID, payment_id: uuid.UUID, outcome: str
) -> dict[str, Any]:
    """The test page's choice. Exists for the test provider only."""
    if st.settings.app_env == "production":
        raise AppError("NOT_FOUND")
    ctx, p = await enter(uow, customer_id, payment_id)
    if p.provider != "sandbox":
        raise AppError("NOT_FOUND")
    await settle.apply(
        uow, ctx, p.id, settle.ProviderStatus(status="succeeded" if outcome == "succeeded" else "failed")
    )
    await uow.session.refresh(p)
    return await payload(uow.session, ctx, p)
