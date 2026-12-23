"""Bills and bar tabs (D117): open, order, send to the kitchen or bar, void, move.

A bill's total is the sum of its items that are not voided; what is owed is that less the
payments. Both are computed here from the rows, never stored and never taken from a client.
Items sent to a station take their recipe out of stock (see stock.py). Payments are in
takings.py.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import MenuItem
from app.models.reservations import BookableResource, Outlet, Reservation, ResourceBooking
from app.models.restaurant import Check, CheckItem, CheckPayment
from app.realtime.outbox import emit, hotel_channel
from app.repositories.hotels import HotelRepository
from app.services import gratuity
from app.services import reservations as engine
from app.services.pricing import PricedCart, money, price_cart
from app.services.restaurant import stock, team

IN_KITCHEN = ("sent", "preparing", "ready")
RECENT = timedelta(hours=18)


async def settings_of(s: AsyncSession, ctx: TenantContext) -> Any:
    settings = await HotelRepository(s, ctx).get_settings()
    if settings is None:
        raise AppError("NOT_FOUND")
    return settings


async def lock_check(
    s: AsyncSession, ctx: TenantContext, check_id: uuid.UUID, *, is_open: bool = True
) -> Check:
    c = (
        await s.execute(
            select(Check).where(Check.hotel_id == ctx.hotel_id, Check.id == check_id).with_for_update()
        )
    ).scalar_one_or_none()
    if c is None:
        raise AppError("NOT_FOUND")
    if is_open and c.status != "open":
        raise AppError("INVALID_TRANSITION", "This bill is closed.", details={"status": c.status})
    return c


async def live_items(s: AsyncSession, ctx: TenantContext, check_id: uuid.UUID) -> list[CheckItem]:
    return list(
        (
            await s.execute(
                select(CheckItem)
                .where(
                    CheckItem.hotel_id == ctx.hotel_id,
                    CheckItem.check_id == check_id,
                    CheckItem.status != "voided",
                )
                .order_by(CheckItem.course, CheckItem.id)
            )
        ).scalars()
    )


def service(i: CheckItem, bp: int) -> tuple[int, int]:
    """The included service on one item, and the VAT inside it (D119)."""
    return gratuity.on(i.line_total_minor, bp, i.vat_rate_bp)


async def owed(s: AsyncSession, ctx: TenantContext, check_id: uuid.UUID) -> tuple[int, int]:
    """(total with the included service, paid) of one bill."""
    bp = (
        await s.execute(select(Check.service_bp).where(Check.hotel_id == ctx.hotel_id, Check.id == check_id))
    ).scalar_one()
    total = sum(i.line_total_minor + service(i, bp)[0] for i in await live_items(s, ctx, check_id))
    paid = (
        await s.execute(
            select(func.coalesce(func.sum(CheckPayment.amount_minor), 0)).where(
                CheckPayment.hotel_id == ctx.hotel_id, CheckPayment.check_id == check_id
            )
        )
    ).scalar_one()
    return total, int(paid)


async def payloads(s: AsyncSession, ctx: TenantContext, rows: list[Check]) -> list[dict[str, Any]]:
    if not rows:
        return []
    ids = [c.id for c in rows]
    items: dict[uuid.UUID, list[CheckItem]] = {i: [] for i in ids}
    for i in (
        await s.execute(
            select(CheckItem)
            .where(CheckItem.hotel_id == ctx.hotel_id, CheckItem.check_id.in_(ids))
            .order_by(CheckItem.course, CheckItem.id)
        )
    ).scalars():
        items[i.check_id].append(i)
    payments: dict[uuid.UUID, list[CheckPayment]] = {i: [] for i in ids}
    for p in (
        await s.execute(
            select(CheckPayment)
            .where(CheckPayment.hotel_id == ctx.hotel_id, CheckPayment.check_id.in_(ids))
            .order_by(CheckPayment.created_at, CheckPayment.id)
        )
    ).scalars():
        payments[p.check_id].append(p)
    tables = {
        i: label
        for i, label in (
            await s.execute(
                select(BookableResource.id, BookableResource.label).where(
                    BookableResource.hotel_id == ctx.hotel_id,
                    BookableResource.id.in_([c.resource_id for c in rows if c.resource_id]),
                )
            )
        ).all()
    }
    people = await team.names(s, [c.server_id for c in rows])
    out = []
    for c in rows:
        cur = c.currency
        live = [i for i in items[c.id] if i.status != "voided"]
        added = [service(i, c.service_bp) for i in live]
        extra = sum(a for a, _ in added)
        total = sum(i.line_total_minor for i in live) + extra
        paid = sum(p.amount_minor for p in payments[c.id])
        reversed_ids = {p.reverses_id for p in payments[c.id] if p.reverses_id}
        out.append(
            {
                "id": c.id,
                "outlet_id": c.outlet_id,
                "number": c.number,
                "kind": c.kind,
                "label": c.label,
                "table": {"id": c.resource_id, "label": tables.get(c.resource_id, "")}
                if c.resource_id
                else None,
                "reservation_id": c.reservation_id,
                "covers": c.covers,
                "server": {"id": c.server_id, "name": people.get(c.server_id, "")},
                "status": c.status,
                "age_checked": c.age_checked_at is not None,
                "void_reason": c.void_reason,
                "opened_at": c.created_at,
                "closed_at": c.closed_at,
                "total": money(total, cur),
                "service": money(extra, cur),
                "service_bp": c.service_bp,
                "tip_offer": money(c.tip_offer_minor, cur) if c.tip_offer_minor else None,
                "bill_requested_at": c.bill_requested_at,
                "vat": money(sum(i.vat_minor for i in live) + sum(v for _, v in added), cur),
                "paid": money(paid, cur),
                "due": money(max(0, total - paid), cur),
                "tips": money(sum(p.tip_minor for p in payments[c.id]), cur),
                "items": [
                    {
                        "id": i.id,
                        "menu_item_id": i.menu_item_id,
                        "name": i.name,
                        "quantity": i.quantity,
                        "unit_price": money(i.unit_price_minor, cur),
                        "line_total": money(i.line_total_minor, cur),
                        "modifiers": i.modifiers,
                        "note": i.note,
                        "seat": i.seat,
                        "course": i.course,
                        "status": i.status,
                        "by_guest": i.customer_id is not None,
                        "void_reason": i.void_reason,
                    }
                    for i in items[c.id]
                ],
                "payments": [
                    {
                        "id": p.id,
                        "method": p.method,
                        "amount": money(p.amount_minor, cur),
                        "tip": money(p.tip_minor, cur),
                        "change": money(p.tendered_minor - p.amount_minor - p.tip_minor, cur)
                        if p.tendered_minor is not None
                        else None,
                        "terminal_reference": p.terminal_reference,
                        "reverses_id": p.reverses_id,
                        "reversed": p.id in reversed_ids,
                        "reason": p.reason,
                        "at": p.created_at,
                    }
                    for p in payments[c.id]
                ],
            }
        )
    return out


async def get_check(uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID) -> dict[str, Any]:
    c = (
        await uow.session.execute(
            select(Check)
            .where(Check.hotel_id == ctx.hotel_id, Check.id == check_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if c is None:
        raise AppError("NOT_FOUND")
    return (await payloads(uow.session, ctx, [c]))[0]


async def list_checks(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, *, closed: bool = False
) -> list[dict[str, Any]]:
    """Open bills, or the ones closed in the last 18 hours (this service and the one before)."""
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    q = select(Check).where(Check.hotel_id == ctx.hotel_id, Check.outlet_id == outlet_id)
    if closed:
        q = q.where(Check.status != "open", Check.closed_at > datetime.now(UTC) - RECENT)
        q = q.order_by(Check.closed_at.desc()).limit(200)
    else:
        q = q.where(Check.status == "open").order_by(Check.created_at)
    return await payloads(s, ctx, list((await s.execute(q)).scalars()))


async def set_service(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, include: bool, reason: str
) -> dict[str, Any]:
    """A manager takes the included service off a bill, or puts it back, before it is paid."""
    s = uow.session
    c = await lock_check(s, ctx, check_id)
    if (await owed(s, ctx, check_id))[1]:
        raise AppError("INVALID_TRANSITION", "Part of this bill is paid. Reverse the payment first.")
    bp = (await gratuity.rule(s, ctx, "restaurant")).percent_bp if include else 0
    await s.execute(
        update(Check).where(Check.hotel_id == ctx.hotel_id, Check.id == check_id).values(service_bp=bp)
    )
    await write_audit(
        s, ctx, "check.service", "check", check_id, reason=reason,
        old_value={"service_bp": c.service_bp}, new_value={"service_bp": bp},
    )  # fmt: skip
    return await get_check(uow, ctx, check_id)


async def _table(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID, resource_id: uuid.UUID) -> None:
    if resource_id not in {r.id for r in await engine._resources(s, ctx, outlet_id)}:
        raise AppError("NOT_FOUND", "That table is not in this restaurant.")


async def _party_at(s: AsyncSession, ctx: TenantContext, resource_id: uuid.UUID) -> Reservation | None:
    """The party sitting at a table now, so its bill knows whose it is."""
    return (
        await s.execute(
            select(Reservation)
            .join(ResourceBooking, ResourceBooking.reservation_id == Reservation.id)
            .where(
                Reservation.hotel_id == ctx.hotel_id,
                Reservation.status == "seated",
                ResourceBooking.resource_id == resource_id,
                ResourceBooking.active.is_(True),
            )
            .order_by(ResourceBooking.starts_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def open_check(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    resource_id, label = body.get("resource_id"), body.get("label")
    if (resource_id is None) == (label is None):
        raise AppError("VALIDATION_FAILED", "Open a bill for a table, or a tab with a name.")
    party = None
    if resource_id is not None:
        await _table(s, ctx, outlet_id, resource_id)
        party = await _party_at(s, ctx, resource_id)
    await s.execute(
        text("INSERT INTO app.check_sequences (hotel_id) VALUES (:h) ON CONFLICT DO NOTHING"),
        {"h": ctx.hotel_id},
    )
    number = (
        await s.execute(
            text(
                "UPDATE app.check_sequences SET next_number = next_number + 1 "
                "WHERE hotel_id = :h RETURNING next_number - 1"
            ),
            {"h": ctx.hotel_id},
        )
    ).scalar_one()
    check_id = (
        await s.execute(
            insert(Check)
            .values(
                hotel_id=ctx.hotel_id,
                outlet_id=outlet_id,
                number=number,
                kind="tab" if resource_id is None else "table",
                label=label,
                resource_id=resource_id,
                reservation_id=party.id if party else None,
                covers=body.get("covers") or (party.party_size if party else 1),
                server_id=ctx.actor_id,
                opened_by=ctx.actor_id,
                currency=(await settings_of(s, ctx)).currency,
                service_bp=(await gratuity.rule(s, ctx, "restaurant")).percent_bp,
            )
            .returning(Check.id)
        )
    ).scalar_one()
    await write_audit(s, ctx, "check.open", "check", check_id, new_value={"number": number, "label": label})
    return await get_check(uow, ctx, check_id)


async def change_check(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    """Move to another table, hand to another waiter, rename a tab, correct the covers."""
    s = uow.session
    c = await lock_check(s, ctx, check_id)
    values = {k: v for k, v in body.items() if v is not None}
    if "resource_id" in values:
        await _table(s, ctx, c.outlet_id, values["resource_id"])
        values["kind"] = "table"  # a bar tab that sits down becomes the table's bill
    if "server_id" in values:
        await team.require_member(s, ctx, values["server_id"])
    if values:
        old = {k: str(getattr(c, k)) for k in values}
        await s.execute(
            update(Check).where(Check.hotel_id == ctx.hotel_id, Check.id == check_id).values(**values)
        )
        await write_audit(
            s, ctx, "check.change", "check", check_id, old_value=old,
            new_value={k: str(v) for k, v in values.items()},
        )  # fmt: skip
    return await get_check(uow, ctx, check_id)


async def _age_check(
    s: AsyncSession, ctx: TenantContext, c: Check, item_ids: list[uuid.UUID], confirmed: bool
) -> None:
    """Alcohol needs someone to have checked the guests' age, once per bill, and says who did."""
    if c.age_checked_at is not None:
        return
    alcohol = (
        await s.execute(
            select(MenuItem.name).where(
                MenuItem.hotel_id == ctx.hotel_id, MenuItem.id.in_(item_ids), MenuItem.is_alcohol.is_(True)
            )
        )
    ).scalars().all()  # fmt: skip
    if not alcohol:
        return
    if not confirmed:
        raise AppError(
            "AGE_CHECK_REQUIRED",
            "Check that everyone drinking is of legal age, then confirm.",
            details={"items": sorted(alcohol)},
        )
    await s.execute(
        update(Check)
        .where(Check.hotel_id == ctx.hotel_id, Check.id == c.id)
        .values(age_checked_by=ctx.actor_id, age_checked_at=datetime.now(UTC))
    )
    await write_audit(s, ctx, "check.age_checked", "check", c.id, new_value={"items": sorted(alcohol)})


async def tell_stations(
    s: AsyncSession, ctx: TenantContext, stations: set[uuid.UUID], event: str, check: Check
) -> None:
    await emit(
        s,
        ctx,
        event,
        [hotel_channel(ctx.hotel_id, f"kitchen:{x}") for x in sorted(stations, key=str)]
        + [hotel_channel(ctx.hotel_id, "ops")],
        {"check_id": str(check.id), "check_number": check.number},
    )


async def insert_items(
    s: AsyncSession,
    ctx: TenantContext,
    c: Check,
    cart: PricedCart,
    lines: list[dict[str, Any]],
    *,
    customer_id: uuid.UUID | None = None,
) -> list[uuid.UUID]:
    """Priced lines onto the bill, in order; from the waiter, or from a guest's phone."""
    ids = [uuid.uuid4() for _ in cart.lines]
    rows = [
        {
            "id": item_id,
            "hotel_id": ctx.hotel_id,
            "check_id": c.id,
            "menu_item_id": p.menu_item_id,
            "station_id": p.station_id,
            "name": p.name,
            "charge_category": p.charge_category,
            "unit_price_minor": p.unit_price_minor,
            "quantity": p.quantity,
            "line_total_minor": p.line_total_minor,
            "vat_rate_bp": p.vat_rate_bp,
            "vat_minor": p.vat_minor,
            "modifiers": [{"group": m.group, "name": m.name} for m in p.modifiers],
            "note": p.note,
            "seat": ln.get("seat"),
            "course": ln.get("course") or 1,
            "added_by": ctx.actor_id,
            "customer_id": customer_id,
        }
        for item_id, p, ln in zip(ids, cart.lines, lines, strict=True)
    ]
    await s.execute(insert(CheckItem), rows)
    return ids


async def add_items(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    c = await lock_check(s, ctx, check_id)
    lines = body["lines"]
    cart = await price_cart(s, ctx, await settings_of(s, ctx), lines)
    await _age_check(s, ctx, c, [ln["menu_item_id"] for ln in lines], bool(body.get("age_confirmed")))
    await insert_items(s, ctx, c, cart, lines)
    if body.get("send"):
        # A guest's order may be waiting on this bill; it is sent on purpose, not along with this.
        waiting = [i for i in await live_items(s, ctx, c.id) if i.status == "new"]
        await send_items(s, ctx, c, only={i.id for i in waiting if i.customer_id is None})
    return await get_check(uow, ctx, check_id)


async def send_items(
    s: AsyncSession, ctx: TenantContext, c: Check, *, course: int | None = None, only: set[Any] | None = None
) -> None:
    items = [
        i
        for i in await live_items(s, ctx, c.id)
        if i.status == "new" and (course is None or i.course == course) and (only is None or i.id in only)
    ]
    if not items:
        raise AppError("INVALID_TRANSITION", "There is nothing new to send.")
    await s.execute(
        update(CheckItem)
        .where(CheckItem.hotel_id == ctx.hotel_id, CheckItem.id.in_([i.id for i in items]))
        .values(status="sent", sent_at=datetime.now(UTC))
    )
    await stock.sell(s, ctx, items)
    await tell_stations(s, ctx, {i.station_id for i in items}, "NEW_TICKET", c)


async def send(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, course: int | None, age_confirmed: bool = False
) -> dict[str, Any]:
    """Sends what is waiting to its kitchen or bar station: everything, or one course. Drinks a
    guest ordered on their phone get their age check here, by the waiter."""
    c = await lock_check(uow.session, ctx, check_id)
    waiting = [
        i.menu_item_id
        for i in await live_items(uow.session, ctx, check_id)
        if i.status == "new" and (course is None or i.course == course)
    ]
    await _age_check(uow.session, ctx, c, waiting, age_confirmed)
    await send_items(uow.session, ctx, c, course=course)
    return await get_check(uow, ctx, check_id)


async def serve(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, item_ids: list[uuid.UUID]
) -> dict[str, Any]:
    s = uow.session
    c = await lock_check(s, ctx, check_id)
    items = [i for i in await live_items(s, ctx, check_id) if i.id in set(item_ids)]
    if len(items) != len(set(item_ids)):
        raise AppError("NOT_FOUND")
    if any(i.status not in IN_KITCHEN for i in items):
        raise AppError("INVALID_TRANSITION", "Only items the kitchen or bar has can be served.")
    await s.execute(
        update(CheckItem)
        .where(CheckItem.hotel_id == ctx.hotel_id, CheckItem.id.in_(item_ids))
        .values(status="served", served_at=datetime.now(UTC))
    )
    await tell_stations(s, ctx, {i.station_id for i in items}, "TICKET_UPDATED", c)
    return await get_check(uow, ctx, check_id)


async def _void(
    s: AsyncSession, ctx: TenantContext, items: list[CheckItem], reason: str | None, restock: bool
) -> None:
    await s.execute(
        update(CheckItem)
        .where(CheckItem.hotel_id == ctx.hotel_id, CheckItem.id.in_([i.id for i in items]))
        .values(status="voided", voided_at=datetime.now(UTC), voided_by=ctx.actor_id, void_reason=reason)
    )
    if restock:
        await stock.put_back(s, ctx, items)


async def void_item(
    uow: UnitOfWork,
    ctx: TenantContext,
    check_id: uuid.UUID,
    item_id: uuid.UUID,
    reason: str | None,
    restock: bool,
    *,
    manager: bool,
) -> dict[str, Any]:
    """Anyone may take off an item that was not sent yet. Once the kitchen or bar has it, a
    manager voids it with a reason, and says whether the ingredients go back into stock."""
    s = uow.session
    c = await lock_check(s, ctx, check_id)
    item = next((i for i in await live_items(s, ctx, check_id) if i.id == item_id), None)
    if item is None:
        raise AppError("NOT_FOUND")
    reason = (reason or "").strip() or None
    if item.status != "new":
        if not manager:
            raise AppError("PERMISSION_DENIED", "Ask a manager to void an item that was already sent.")
        if reason is None:
            raise AppError("REASON_REQUIRED", "Say why this item is voided.")
    total, paid = await owed(s, ctx, check_id)
    if total - item.line_total_minor < paid:
        raise AppError("ALREADY_PAID", "This item is already paid for. Reverse the payment first.")
    await _void(s, ctx, [item], reason, restock and item.status != "new")
    if item.status != "new":
        await write_audit(
            s, ctx, "check.item_void", "check", check_id, reason=reason,
            old_value={"item": item.name, "quantity": item.quantity, "status": item.status,
                       "line_total_minor": item.line_total_minor},
            new_value={"restocked": restock},
        )  # fmt: skip
        await tell_stations(s, ctx, {item.station_id}, "TICKET_UPDATED", c)
    return await get_check(uow, ctx, check_id)


async def void_check(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, reason: str, restock: bool, *, manager: bool
) -> dict[str, Any]:
    """Closes a bill nobody will pay. An empty one: anyone. Otherwise a manager."""
    s = uow.session
    c = await lock_check(s, ctx, check_id)
    items = await live_items(s, ctx, check_id)
    total, paid = await owed(s, ctx, check_id)
    if paid > 0:
        raise AppError("ALREADY_PAID", "This bill has a payment. Reverse it first.")
    if any(i.status != "new" for i in items) and not manager:
        raise AppError("PERMISSION_DENIED", "Ask a manager to void a bill with items already sent.")
    sent = [i for i in items if i.status != "new"]
    if items:
        await _void(s, ctx, items, reason, False)
        if restock and sent:
            await stock.put_back(s, ctx, sent)
    await s.execute(
        update(Check)
        .where(Check.hotel_id == ctx.hotel_id, Check.id == check_id)
        .values(status="voided", void_reason=reason, closed_at=datetime.now(UTC))
    )
    await write_audit(
        s, ctx, "check.void", "check", check_id, reason=reason,
        old_value={"total_minor": total}, new_value={"restocked": restock},
    )  # fmt: skip
    if sent:
        await tell_stations(s, ctx, {i.station_id for i in sent}, "TICKET_UPDATED", c)
    return await get_check(uow, ctx, check_id)


async def outlet_name(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID) -> str:
    return (
        await s.execute(select(Outlet.name).where(Outlet.hotel_id == ctx.hotel_id, Outlet.id == outlet_id))
    ).scalar_one()
