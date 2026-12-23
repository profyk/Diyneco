"""Kitchen and bar tickets for restaurant bills (D117). Like the kitchen board for room service:
no prices, and a display only sees and changes items of its own stations."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update

from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import KitchenStation
from app.models.reservations import BookableResource, Outlet
from app.models.restaurant import Check, CheckItem
from app.services.restaurant.checks import IN_KITCHEN, lock_check, tell_stations

STEPS: dict[str, tuple[tuple[str, ...], str]] = {
    "start": (("sent",), "preparing"),
    "ready": (("sent", "preparing"), "ready"),
    "unready": (("ready",), "preparing"),
}


async def tickets(uow: UnitOfWork, ctx: TenantContext, stations: set[uuid.UUID]) -> list[dict[str, Any]]:
    """One ticket per bill and sending: what is not served yet, oldest first."""
    if not stations:
        return []
    rows = (
        await uow.session.execute(
            select(CheckItem, Check, Outlet.name, BookableResource.label, KitchenStation.name)
            .join(Check, Check.id == CheckItem.check_id)
            .join(Outlet, Outlet.id == Check.outlet_id)
            .join(KitchenStation, KitchenStation.id == CheckItem.station_id)
            .outerjoin(BookableResource, BookableResource.id == Check.resource_id)
            .where(
                CheckItem.hotel_id == ctx.hotel_id,
                CheckItem.station_id.in_(stations),
                CheckItem.status.in_(IN_KITCHEN),
            )
            .order_by(CheckItem.sent_at, CheckItem.course, CheckItem.id)
        )
    ).all()
    out: dict[tuple[uuid.UUID, datetime | None], dict[str, Any]] = {}
    for item, check, outlet, table, station in rows:
        t = out.setdefault(
            (check.id, item.sent_at),
            {
                "check_id": check.id,
                "number": check.number,
                "outlet": outlet,
                "place": f"Table {table}" if table else check.label or "",
                "covers": check.covers,
                "sent_at": item.sent_at,
                "items": [],
            },
        )
        t["items"].append(
            {
                "id": item.id,
                "name": item.name,
                "quantity": item.quantity,
                "note": item.note,
                "modifiers": item.modifiers,
                "seat": item.seat,
                "course": item.course,
                "station": {"id": item.station_id, "name": station},
                "status": item.status,
            }
        )
    return list(out.values())


async def step(
    uow: UnitOfWork, ctx: TenantContext, item_id: uuid.UUID, action: str, stations: set[uuid.UUID]
) -> None:
    s = uow.session
    found = select(CheckItem).where(
        CheckItem.hotel_id == ctx.hotel_id, CheckItem.id == item_id, CheckItem.station_id.in_(stations)
    )
    item = (await s.execute(found)).scalar_one_or_none()
    if item is None:
        raise AppError("NOT_FOUND")
    check = await lock_check(s, ctx, item.check_id, is_open=False)
    item = (await s.execute(found.execution_options(populate_existing=True))).scalar_one()
    sources, target = STEPS[action]
    if item.status not in sources:
        raise AppError("INVALID_TRANSITION", details={"status": item.status})
    await s.execute(
        update(CheckItem)
        .where(CheckItem.hotel_id == ctx.hotel_id, CheckItem.id == item_id)
        .values(status=target, ready_at=datetime.now(UTC) if target == "ready" else None)
    )
    await tell_stations(
        s, ctx, {item.station_id}, "TICKET_READY" if target == "ready" else "TICKET_UPDATED", check
    )
