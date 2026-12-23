"""Back-of-house stock (D117): kitchen, bar and store room.

Every change is a movement; on_hand is their running sum, kept in the same transaction with the
item row locked. Sending an item to the kitchen or bar takes its recipe out of stock. Selling is
never blocked by a stock figure: the count can be wrong, the guest at the table is not. A
negative figure says "count this".
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import MenuItem
from app.models.restaurant import CheckItem, RecipeLine, StockItem, StockMovement, Supplier
from app.repositories.hotels import HotelRepository
from app.services.pricing import money


async def _currency(s: AsyncSession, ctx: TenantContext) -> str:
    settings = await HotelRepository(s, ctx).get_settings()
    if settings is None:
        raise AppError("NOT_FOUND")
    return str(settings.currency)


async def _lock(s: AsyncSession, ctx: TenantContext, ids: set[uuid.UUID]) -> dict[uuid.UUID, StockItem]:
    """Always in id order, so two bills using the same ingredients cannot deadlock."""
    rows = (
        await s.execute(
            select(StockItem)
            .where(StockItem.hotel_id == ctx.hotel_id, StockItem.id.in_(ids))
            .order_by(StockItem.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalars()
    return {r.id: r for r in rows}


async def _move(s: AsyncSession, ctx: TenantContext, item: StockItem, quantity: int, **values: Any) -> None:
    item.on_hand_milli += quantity
    await s.flush()
    await s.execute(
        insert(StockMovement).values(
            hotel_id=ctx.hotel_id,
            stock_item_id=item.id,
            quantity_milli=quantity,
            balance_milli=item.on_hand_milli,
            created_by=ctx.actor_id,
            **{"unit_cost_minor": item.unit_cost_minor, **values},
        )
    )


# --- Called by bills ---------------------------------------------------------------------------


async def sell(s: AsyncSession, ctx: TenantContext, items: list[CheckItem]) -> None:
    recipes: dict[uuid.UUID, list[RecipeLine]] = defaultdict(list)
    for r in (
        await s.execute(
            select(RecipeLine)
            .where(
                RecipeLine.hotel_id == ctx.hotel_id,
                RecipeLine.menu_item_id.in_({i.menu_item_id for i in items}),
            )
            .order_by(RecipeLine.stock_item_id)
        )
    ).scalars():
        recipes[r.menu_item_id].append(r)
    locked = await _lock(s, ctx, {r.stock_item_id for rs in recipes.values() for r in rs})
    for i in items:
        for r in recipes.get(i.menu_item_id, []):
            await _move(
                s,
                ctx,
                locked[r.stock_item_id],
                -r.quantity_milli * i.quantity,
                kind="sold",
                check_item_id=i.id,
            )


async def put_back(s: AsyncSession, ctx: TenantContext, items: list[CheckItem]) -> None:
    """Returns exactly what each item took, even if the recipe changed since."""
    sold = list(
        (
            await s.execute(
                select(StockMovement).where(
                    StockMovement.hotel_id == ctx.hotel_id,
                    StockMovement.kind == "sold",
                    StockMovement.check_item_id.in_([i.id for i in items]),
                )
            )
        ).scalars()
    )
    locked = await _lock(s, ctx, {m.stock_item_id for m in sold})
    for m in sold:
        await _move(
            s, ctx, locked[m.stock_item_id], -m.quantity_milli, kind="returned", check_item_id=m.check_item_id
        )


# --- Items and suppliers -----------------------------------------------------------------------


def _item(i: StockItem, suppliers: dict[uuid.UUID, str]) -> dict[str, Any]:
    low = i.on_hand_milli <= i.reorder_milli
    return {
        "id": i.id,
        "name": i.name,
        "area": i.area,
        "unit": i.unit,
        "supplier": {"id": i.supplier_id, "name": suppliers.get(i.supplier_id, "")}
        if i.supplier_id
        else None,
        "on_hand_milli": i.on_hand_milli,
        "reorder_milli": i.reorder_milli,
        "par_milli": i.par_milli,
        "low": low,
        "to_order_milli": max(0, i.par_milli - i.on_hand_milli) if low else 0,
        "unit_cost": money(i.unit_cost_minor, i.currency),
        "value": money(max(0, i.on_hand_milli) * i.unit_cost_minor // 1000, i.currency),
    }


async def list_items(uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    s = uow.session
    items = list(
        (
            await s.execute(
                select(StockItem)
                .where(StockItem.hotel_id == ctx.hotel_id, StockItem.deleted_at.is_(None))
                .order_by(StockItem.area, func.lower(StockItem.name))
            )
        ).scalars()
    )
    names = {x["id"]: x["name"] for x in await list_suppliers(uow, ctx)}
    out = [_item(i, names) for i in items]
    return {
        "data": out,
        "low": sum(x["low"] for x in out),
        "value": money(sum(x["value"]["amount_minor"] for x in out), await _currency(s, ctx)),
    }


async def _supplier(s: AsyncSession, ctx: TenantContext, supplier_id: uuid.UUID | None) -> None:
    if supplier_id is None:
        return
    found = select(Supplier.id).where(
        Supplier.hotel_id == ctx.hotel_id, Supplier.id == supplier_id, Supplier.deleted_at.is_(None)
    )
    if (await s.execute(found)).first() is None:
        raise AppError("NOT_FOUND", "That supplier is not on your list.")


async def _live_item(s: AsyncSession, ctx: TenantContext, item_id: uuid.UUID) -> StockItem:
    i = (await _lock(s, ctx, {item_id})).get(item_id)
    if i is None or i.deleted_at is not None:
        raise AppError("NOT_FOUND")
    return i


async def put_item(
    uow: UnitOfWork, ctx: TenantContext, item_id: uuid.UUID | None, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    await _supplier(s, ctx, body.get("supplier_id"))
    try:
        async with s.begin_nested():
            if item_id is None:
                i = (
                    await s.execute(
                        insert(StockItem)
                        .values(hotel_id=ctx.hotel_id, currency=await _currency(s, ctx), **body)
                        .returning(StockItem)
                    )
                ).scalar_one()
            else:
                i = await _live_item(s, ctx, item_id)
                if i.unit != body["unit"] and i.on_hand_milli:
                    raise AppError("INVALID_TRANSITION", "Count this item to zero before changing its unit.")
                for k, v in body.items():
                    setattr(i, k, v)
                await s.flush()
    except IntegrityError as e:
        raise AppError("VALIDATION_FAILED", "There is already an item with that name in this area.") from e
    await write_audit(
        s, ctx, "stock.item", "stock_item", i.id, new_value={k: str(v) for k, v in body.items()}
    )
    names = {x["id"]: x["name"] for x in await list_suppliers(uow, ctx)}
    return _item(i, names)


async def delete_item(uow: UnitOfWork, ctx: TenantContext, item_id: uuid.UUID) -> None:
    s = uow.session
    i = await _live_item(s, ctx, item_id)
    used = (
        await s.execute(
            select(MenuItem.name)
            .join(RecipeLine, RecipeLine.menu_item_id == MenuItem.id)
            .where(
                RecipeLine.hotel_id == ctx.hotel_id,
                RecipeLine.stock_item_id == item_id,
                MenuItem.deleted_at.is_(None),
            )
        )
    ).scalars().all()  # fmt: skip
    if used:
        raise AppError(
            "INVALID_TRANSITION", f"Still in the recipe of {', '.join(sorted(used)[:5])}.",
            details={"menu_items": sorted(used)},
        )  # fmt: skip
    i.deleted_at = func.now()
    await s.flush()
    await write_audit(s, ctx, "stock.item_delete", "stock_item", item_id, old_value={"name": i.name})


async def list_suppliers(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    rows = (
        await uow.session.execute(
            select(Supplier)
            .where(Supplier.hotel_id == ctx.hotel_id, Supplier.deleted_at.is_(None))
            .order_by(func.lower(Supplier.name))
        )
    ).scalars()
    return [{"id": r.id, "name": r.name, "phone": r.phone, "email": r.email, "note": r.note} for r in rows]


async def put_supplier(
    uow: UnitOfWork, ctx: TenantContext, supplier_id: uuid.UUID | None, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    await _supplier(s, ctx, supplier_id)
    try:
        async with s.begin_nested():
            if supplier_id is None:
                supplier_id = (
                    await s.execute(
                        insert(Supplier).values(hotel_id=ctx.hotel_id, **body).returning(Supplier.id)
                    )
                ).scalar_one()
            else:
                await s.execute(
                    update(Supplier)
                    .where(Supplier.hotel_id == ctx.hotel_id, Supplier.id == supplier_id)
                    .values(**body)
                )
    except IntegrityError as e:
        raise AppError("VALIDATION_FAILED", "There is already a supplier with that name.") from e
    await write_audit(s, ctx, "stock.supplier", "supplier", supplier_id, new_value={"name": body["name"]})
    return {"id": supplier_id, **body}


# --- Receiving, counting, write-offs -----------------------------------------------------------


async def _many(
    s: AsyncSession, ctx: TenantContext, lines: list[dict[str, Any]]
) -> dict[uuid.UUID, StockItem]:
    ids = {x["stock_item_id"] for x in lines}
    if len(ids) != len(lines):
        raise AppError("VALIDATION_FAILED", "Each item can be listed once.")
    items = await _lock(s, ctx, ids)
    if len(items) != len(ids) or any(i.deleted_at for i in items.values()):
        raise AppError("NOT_FOUND")
    return items


async def receive(uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    """A delivery. The unit cost becomes the weighted average of what is there and what came."""
    s = uow.session
    await _supplier(s, ctx, body.get("supplier_id"))
    items = await _many(s, ctx, body["lines"])
    total = 0
    for ln in body["lines"]:
        i, qty, cost = items[ln["stock_item_id"]], ln["quantity_milli"], ln["unit_cost"]
        if cost["currency"] != i.currency:
            raise AppError("AMOUNT_INVALID", "Currency must match the hotel's currency.")
        held, price = max(0, i.on_hand_milli), int(cost["amount_minor"])
        i.unit_cost_minor = (held * i.unit_cost_minor + qty * price + (held + qty) // 2) // (held + qty)
        await _move(
            s, ctx, i, qty, kind="received", unit_cost_minor=price,
            supplier_id=body.get("supplier_id"), reference=body.get("reference"),
        )  # fmt: skip
        total += qty * price // 1000
    await write_audit(
        s, ctx, "stock.receive", "stock", None,
        new_value={"lines": len(items), "total_minor": total, "reference": body.get("reference")},
    )  # fmt: skip
    return await list_items(uow, ctx)


async def waste(uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    s = uow.session
    i = await _live_item(s, ctx, body["stock_item_id"])
    await _move(s, ctx, i, -body["quantity_milli"], kind="wasted", reason=body["reason"])
    await write_audit(
        s, ctx, "stock.waste", "stock_item", i.id, reason=body["reason"],
        new_value={"quantity_milli": body["quantity_milli"]},
    )  # fmt: skip
    return await list_items(uow, ctx)


async def count(uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    """A stock take: what is really on the shelf. The difference is recorded per item."""
    s = uow.session
    items = await _many(s, ctx, body["lines"])
    off = {}
    for ln in body["lines"]:
        i = items[ln["stock_item_id"]]
        difference = ln["counted_milli"] - i.on_hand_milli
        if difference:
            off[i.name] = difference
        await _move(s, ctx, i, difference, kind="counted", reason=body.get("note"))
    await write_audit(
        s, ctx, "stock.count", "stock", None, new_value={"counted": len(items), "differences": off},
        reason=body.get("note"),
    )  # fmt: skip
    return await list_items(uow, ctx)


async def movements(uow: UnitOfWork, ctx: TenantContext, item_id: uuid.UUID) -> list[dict[str, Any]]:
    s = uow.session
    i = await _live_item(s, ctx, item_id)
    rows = (
        await s.execute(
            select(StockMovement)
            .where(StockMovement.hotel_id == ctx.hotel_id, StockMovement.stock_item_id == item_id)
            .order_by(StockMovement.created_at.desc(), StockMovement.id.desc())
            .limit(200)
        )
    ).scalars()
    return [
        {
            "id": m.id,
            "kind": m.kind,
            "quantity_milli": m.quantity_milli,
            "balance_milli": m.balance_milli,
            "unit_cost": money(m.unit_cost_minor, i.currency),
            "reference": m.reference,
            "reason": m.reason,
            "at": m.created_at,
        }
        for m in rows
    ]


# --- Recipes -------------------------------------------------------------------------------------


async def list_recipes(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    """Every live menu item, what one portion uses, and what that costs."""
    s = uow.session
    menu = list(
        (
            await s.execute(
                select(MenuItem)
                .where(MenuItem.hotel_id == ctx.hotel_id, MenuItem.deleted_at.is_(None))
                .order_by(func.lower(MenuItem.name))
            )
        ).scalars()
    )
    lines: dict[uuid.UUID, list[dict[str, Any]]] = defaultdict(list)
    cost: dict[uuid.UUID, int] = defaultdict(int)
    for r, i in (
        await s.execute(
            select(RecipeLine, StockItem)
            .join(StockItem, StockItem.id == RecipeLine.stock_item_id)
            .where(RecipeLine.hotel_id == ctx.hotel_id)
            .order_by(func.lower(StockItem.name))
        )
    ).all():
        lines[r.menu_item_id].append(
            {"stock_item_id": i.id, "name": i.name, "unit": i.unit, "quantity_milli": r.quantity_milli}
        )
        cost[r.menu_item_id] += r.quantity_milli * i.unit_cost_minor
    return [
        {
            "menu_item_id": m.id,
            "name": m.name,
            "price": money(m.price_minor, m.currency),
            "is_alcohol": m.is_alcohol,
            "lines": lines[m.id],
            "cost": money((cost[m.id] + 500) // 1000, m.currency),
        }
        for m in menu
    ]


async def put_recipe(
    uow: UnitOfWork, ctx: TenantContext, menu_item_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    m = (
        await s.execute(
            select(MenuItem)
            .where(
                MenuItem.hotel_id == ctx.hotel_id, MenuItem.id == menu_item_id, MenuItem.deleted_at.is_(None)
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if m is None:
        raise AppError("NOT_FOUND")
    if body["lines"]:
        await _many(s, ctx, body["lines"])
    await s.execute(
        delete(RecipeLine).where(RecipeLine.hotel_id == ctx.hotel_id, RecipeLine.menu_item_id == menu_item_id)
    )
    if body["lines"]:
        await s.execute(
            insert(RecipeLine),
            [{"hotel_id": ctx.hotel_id, "menu_item_id": menu_item_id, **x} for x in body["lines"]],
        )
    old = m.is_alcohol
    m.is_alcohol = body["is_alcohol"]
    await s.flush()
    await write_audit(
        s, ctx, "stock.recipe", "menu_item", menu_item_id, old_value={"is_alcohol": old},
        new_value={"is_alcohol": body["is_alcohol"], "ingredients": len(body["lines"])},
    )  # fmt: skip
    return next(x for x in await list_recipes(uow, ctx) if x["menu_item_id"] == menu_item_id)
