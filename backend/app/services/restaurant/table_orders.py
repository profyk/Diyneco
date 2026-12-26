"""Guests order from their table on their own phone (D120).

The table's QR code carries a random token. It opens the menu and this table, and nothing else.
An order always joins the bill a waiter opened for the table, so someone who only has a photo of
the code cannot order once the party has left and the bill is closed. The outlet decides whether
an order goes straight to the kitchen or waits for the waiter. Alcohol always waits for the
waiter until they have checked the guests' age.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.core.qr import qr_svg
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.domain import MenuItem
from app.models.reservations import BookableResource, Outlet, Reservation
from app.models.restaurant import Check, CheckItem
from app.realtime.outbox import emit, hotel_channel
from app.repositories.hotels import HotelRepository
from app.services import gratuity, guest
from app.services import reservations as engine
from app.services.pricing import PricedCart, price_cart, quote_payload
from app.services.restaurant import checks

MAX_WAITING = 60  # items on one bill that the waiter has not looked at yet


class Table:
    def __init__(self, ctx: TenantContext, hotel: Any, outlet: Outlet, resource: BookableResource) -> None:
        self.ctx, self.hotel, self.outlet, self.resource = ctx, hotel, outlet, resource


async def enter(uow: UnitOfWork, customer_id: uuid.UUID, token: str) -> Table:
    s = uow.session
    row = (await s.execute(text("SELECT * FROM app.table_by_order_token(:t)"), {"t": token})).first()
    if row is None:
        raise AppError("NOT_FOUND", "This table code does not work any more. Please ask your waiter.")
    ctx = TenantContext(
        hotel_id=row.hotel_id, actor_type="system", actor_id=None, actor_label=f"traveller:{customer_id}"
    )
    await set_tenant(s, ctx.hotel_id)
    hotel = await HotelRepository(s, ctx).get()
    if hotel is None or hotel.status != "active":
        raise AppError("HOTEL_SUSPENDED", "Ordering is unavailable right now. Please ask your waiter.")
    outlet = await engine._outlet(s, ctx, row.outlet_id)
    resource = (
        await s.execute(
            select(BookableResource).where(
                BookableResource.hotel_id == ctx.hotel_id, BookableResource.id == row.resource_id
            )
        )
    ).scalar_one()
    return Table(ctx, hotel, outlet, resource)


async def _bill(s: AsyncSession, t: Table, *, lock: bool = False) -> Check | None:
    """The table's open bill; the newest, if a table was split over several."""
    q = (
        select(Check)
        .where(Check.hotel_id == t.ctx.hotel_id, Check.resource_id == t.resource.id, Check.status == "open")
        .order_by(Check.created_at.desc())
        .limit(1)
    )
    return (await s.execute(q.with_for_update() if lock else q)).scalar_one_or_none()


async def _mine(s: AsyncSession, t: Table, c: Check, customer_id: uuid.UUID) -> bool:
    """The bill's content is for the people at the table: they ordered on it, or booked it."""
    ordered = (
        await s.execute(
            select(CheckItem.id)
            .where(
                CheckItem.hotel_id == t.ctx.hotel_id,
                CheckItem.check_id == c.id,
                CheckItem.customer_id == customer_id,
            )
            .limit(1)
        )
    ).first()
    if ordered or c.reservation_id is None:
        return ordered is not None
    booked = (
        await s.execute(select(Reservation.customer_id).where(Reservation.id == c.reservation_id))
    ).scalar_one()
    return booked == customer_id


async def my_bill(s: AsyncSession, t: Table, customer_id: uuid.UUID) -> Check | None:
    """The table's open bill, locked, if this guest is one of the party."""
    c = await _bill(s, t, lock=True)
    return c if c is not None and await _mine(s, t, c, customer_id) else None


async def view(uow: UnitOfWork, t: Table, customer_id: uuid.UUID) -> dict[str, Any]:
    s = uow.session
    c = await _bill(s, t)
    bill = None
    if c is not None and await _mine(s, t, c, customer_id):
        p = await checks.get_check(uow, t.ctx, c.id)
        keep = ("number", "total", "service", "service_bp", "vat", "paid", "due", "tip_offer")
        bill = {
            **{k: p[k] for k in keep},
            "bill_requested_at": p["bill_requested_at"],
            "server": p["server"]["name"].split()[0] if p["server"]["name"] else "",
            "items": [
                {k: i[k] for k in ("id", "name", "quantity", "line_total", "status", "note", "by_guest")}
                for i in p["items"]
                if i["status"] != "voided"
            ],
        }
    return {
        "property": t.hotel.name,
        "outlet": t.outlet.name,
        "table": t.resource.label,
        "ordering": "open" if c is not None else "ask_waiter",
        "confirmed_by_waiter": t.outlet.guest_orders == "approve",
        "service": (await gratuity.rule(s, t.ctx, "restaurant")).payload(),
        "bill": bill,
    }


async def menu(st: AppState, uow: UnitOfWork, t: Table) -> dict[str, Any]:
    return await guest.menu(st, uow, t.ctx, "restaurant")


async def _price(uow: UnitOfWork, t: Table, c: Check, lines: list[dict[str, Any]]) -> PricedCart:
    settings = await checks.settings_of(uow.session, t.ctx)
    cart = await price_cart(uow.session, t.ctx, settings, lines, service_bp=c.service_bp)
    cart.vat_minor -= cart.fee_vat_minor  # the room-service fee has no place at a table
    cart.fee_minor = cart.fee_vat_minor = 0
    return cart


async def _open_bill(s: AsyncSession, t: Table, *, lock: bool = False) -> Check:
    c = await _bill(s, t, lock=lock)
    if c is None:
        raise AppError("INVALID_TRANSITION", "Please ask your waiter to open a bill for your table first.")
    return c


async def quote(uow: UnitOfWork, t: Table, lines: list[dict[str, Any]]) -> dict[str, Any]:
    c = await _open_bill(uow.session, t)
    return {**quote_payload(await _price(uow, t, c, lines)), "needs_approval": False}


async def order(uow: UnitOfWork, t: Table, customer_id: uuid.UUID, body: dict[str, Any]) -> dict[str, Any]:
    s, ctx = uow.session, t.ctx
    c = await _open_bill(s, t, lock=True)
    lines = body["lines"]
    cart = await _price(uow, t, c, lines)
    quoted = body["quoted_total"]
    if quoted["currency"] != cart.currency or quoted["amount_minor"] != cart.total_minor:
        raise AppError(
            "PRICE_CHANGED",
            "Prices changed since you looked. Please check the new total.",
            details={"quote": {**quote_payload(cart), "needs_approval": False}},
        )
    waiting = sum(i.quantity for i in await checks.live_items(s, ctx, c.id) if i.status == "new")
    if waiting + sum(p.quantity for p in cart.lines) > MAX_WAITING:
        raise AppError("ORDER_TOO_LARGE", "Your waiter is still confirming your last order.")
    ids = await checks.insert_items(s, ctx, c, cart, lines, customer_id=customer_id)
    alcohol = set(
        (
            await s.execute(
                select(MenuItem.id).where(
                    MenuItem.hotel_id == ctx.hotel_id,
                    MenuItem.id.in_([p.menu_item_id for p in cart.lines]),
                    MenuItem.is_alcohol.is_(True),
                )
            )
        ).scalars()
    )
    ready = {
        item_id
        for item_id, p in zip(ids, cart.lines, strict=True)
        if t.outlet.guest_orders == "direct" and (c.age_checked_at or p.menu_item_id not in alcohol)
    }
    if ready:
        await checks.send_items(s, ctx, c, only=ready)
    await write_audit(
        s, ctx, "check.guest_order", "check", c.id,
        new_value={"items": len(ids), "sent": len(ready), "total_minor": cart.total_minor},
    )  # fmt: skip
    await _tell_waiters(s, t, c, "GUEST_TABLE_ORDER")
    return await view(uow, t, customer_id)


async def ask_for_bill(
    uow: UnitOfWork, t: Table, customer_id: uuid.UUID, tip: dict[str, Any] | None
) -> dict[str, Any]:
    """Calls the waiter to settle up, with the extra tip the guest would like to leave."""
    s = uow.session
    c = await _open_bill(s, t, lock=True)
    if not await _mine(s, t, c, customer_id):
        raise AppError("NOT_FOUND")
    if tip is not None and tip["currency"] != c.currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the bill's currency.")
    await s.execute(
        update(Check)
        .where(Check.hotel_id == t.ctx.hotel_id, Check.id == c.id)
        .values(
            bill_requested_at=datetime.now(UTC),
            tip_offer_minor=(tip["amount_minor"] or None) if tip else None,
        )
    )
    await write_audit(s, t.ctx, "check.bill_requested", "check", c.id)
    await _tell_waiters(s, t, c, "BILL_REQUESTED")
    return await view(uow, t, customer_id)


async def _tell_waiters(s: AsyncSession, t: Table, c: Check, event: str) -> None:
    await emit(
        s,
        t.ctx,
        event,
        [hotel_channel(t.ctx.hotel_id, "ops")],
        {"check_id": str(c.id), "check_number": c.number, "table": t.resource.label},
    )


async def codes(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID
) -> list[dict[str, Any]]:
    """What to print for each table."""
    await engine._outlet(uow.session, ctx, outlet_id)
    site = (st.settings.marketplace_url or "http://localhost:3007").rstrip("/")
    out = []
    for r in await engine._resources(uow.session, ctx, outlet_id):
        if r.kind != "table":
            continue
        url = f"{site}/table#t={r.order_token}"
        out.append({"id": r.id, "label": r.label, "zone": r.zone, "url": url, "qr_svg": qr_svg(url)})
    return out


async def new_code(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, resource_id: uuid.UUID) -> None:
    """Replaces a table's code; the printed one stops working at once."""
    s = uow.session
    if resource_id not in {r.id for r in await engine._resources(s, ctx, outlet_id)}:
        raise AppError("NOT_FOUND")
    await s.execute(
        update(BookableResource)
        .where(BookableResource.hotel_id == ctx.hotel_id, BookableResource.id == resource_id)
        .values(order_token=text("encode(extensions.gen_random_bytes(12), 'hex')"))
    )
    await write_audit(s, ctx, "outlet.table_code", "resource", resource_id)


async def public_menu(st: AppState, uow: UnitOfWork, slug: str) -> dict[str, Any]:
    """The menu of a live property, for anyone deciding where to eat. Looking only."""
    ctx = await engine._in_property(uow.session, slug)
    result = await guest.menu(st, uow, ctx, "restaurant")
    await set_tenant(uow.session, None)
    return result
