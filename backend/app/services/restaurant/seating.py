"""Seating walk-ins at a table that is free now (D116)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork
from app.models.reservations import BookableResource, Reservation, ResourceBooking, WaitlistEntry
from app.services import reservations as engine
from app.services.restaurant.live_floor import tables_now
from app.services.restaurant.waitlist import OPEN, lock_entry


async def _clear_turnover(s: AsyncSession, ctx: TenantContext, ids: list[uuid.UUID], now: datetime) -> None:
    """Staff seat someone at a table that was just cleared: its turnover time is over."""
    done = select(Reservation.id).where(
        Reservation.hotel_id == ctx.hotel_id, Reservation.status == "completed"
    )
    await s.execute(
        update(ResourceBooking)
        .where(
            ResourceBooking.hotel_id == ctx.hotel_id,
            ResourceBooking.resource_id.in_(ids),
            ResourceBooking.active.is_(True),
            ResourceBooking.ends_at > now,
            ResourceBooking.starts_at <= now,
            ResourceBooking.reservation_id.in_(done),
        )
        .values(active=False)
    )


async def walk_in(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    """Seats a party that is standing at the door, now. Without a chosen table, the smallest one
    that is free now and seats them is taken."""
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    tz = await engine._zone(s, ctx)
    now = datetime.now(UTC)
    entry = await lock_entry(s, ctx, body["waitlist_entry_id"]) if body.get("waitlist_entry_id") else None
    if entry is not None and (entry.outlet_id != outlet_id or entry.status not in OPEN):
        raise AppError("INVALID_TRANSITION", "This party is no longer waiting here.")
    party = int(body["party_size"])
    resources = await engine._resources(s, ctx, outlet_id)
    # Lock the tables first, so two hosts seating at once see each other's party.
    await s.execute(
        select(BookableResource.id)
        .where(BookableResource.hotel_id == ctx.hotel_id, BookableResource.outlet_id == outlet_id)
        .order_by(BookableResource.id)
        .with_for_update()
    )
    states = {t["id"]: t["state"] for t in await tables_now(s, ctx, resources, tz, now)}
    local = now.astimezone(tz)
    request: dict[str, Any] = {
        "outlet_id": outlet_id,
        "date": local.date(),
        "time": local.time().replace(second=0, microsecond=0),
        "party_size": party,
        "duration_minutes": body.get("duration_minutes"),
        "guest_name": body.get("guest_name") or (entry.guest_name if entry else "Walk-in"),
        "guest_phone": body.get("guest_phone") or (entry.guest_phone if entry else None),
        "preferences": list(entry.preferences) if entry else None,
    }
    chosen = list(body.get("resource_ids") or [])
    if chosen:
        for x in chosen:
            if states.get(x) not in (None, "free", "turnover"):
                raise AppError("SLOT_NOT_AVAILABLE", "Someone is at that table, or it is reserved now.")
        await _clear_turnover(s, ctx, chosen, now)
        options = [chosen]
    else:
        options = [
            [r.id]
            for r in sorted(resources, key=lambda r: (r.max_capacity, r.sort_order, r.label))
            if states[r.id] == "free" and engine._fits(r, party)
        ]
    made = None
    for ids in options:
        try:
            # A refused attempt leaves nothing behind before the next table is tried.
            async with s.begin_nested():
                made = await engine.create(st, uow, ctx, {**request, "resource_ids": ids}, channel="walk_in")
            break
        except AppError as e:
            if e.code != "SLOT_NOT_AVAILABLE" or chosen:
                raise
    if made is None:
        raise AppError(
            "SLOT_NOT_AVAILABLE",
            "No table is free for long enough now. Add the party to the waitlist, "
            "or choose a table and a shorter visit.",
        )
    seated = await engine.transition(st, uow, ctx, made["id"], "seat")
    if entry is not None:
        await s.execute(
            update(WaitlistEntry)
            .where(WaitlistEntry.hotel_id == ctx.hotel_id, WaitlistEntry.id == entry.id)
            .values(
                status="seated",
                reservation_id=made["id"],
                closed_at=now,
                version=WaitlistEntry.version + 1,
            )
        )
        await write_audit(
            s,
            ctx,
            "waitlist.seat",
            "waitlist_entry",
            entry.id,
            new_value={"reservation": made["reference"]},
        )
    return seated
