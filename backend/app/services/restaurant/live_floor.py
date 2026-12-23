"""The host's live floor (D116): who is at each table now, and who is next. A party stays at its
table until staff complete the visit, even past the planned end."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import TenantContext, UnitOfWork
from app.models.reservations import BookableResource, Reservation, ResourceBooking
from app.services import reservations as engine
from app.services.restaurant.floor_plans import plans_of
from app.services.restaurant.waitlist import waiting

NEXT_HOURS = 12


def _party(r: Reservation, tz: ZoneInfo) -> dict[str, Any]:
    return {
        "id": r.id,
        "reference": r.reference,
        "status": r.status,
        "guest_name": r.guest_name,
        "party_size": r.party_size,
        "starts_at": r.starts_at,
        "ends_at": r.ends_at,
        "local_time": r.starts_at.astimezone(tz).strftime("%H:%M"),
        "channel": r.channel,
    }


async def tables_now(
    s: AsyncSession, ctx: TenantContext, resources: list[BookableResource], tz: ZoneInfo, now: datetime
) -> list[dict[str, Any]]:
    rows = (
        await s.execute(
            select(ResourceBooking, Reservation)
            .outerjoin(Reservation, Reservation.id == ResourceBooking.reservation_id)
            .where(
                ResourceBooking.hotel_id == ctx.hotel_id,
                ResourceBooking.resource_id.in_([r.id for r in resources]),
                ResourceBooking.active.is_(True),
                ResourceBooking.starts_at < now + timedelta(hours=NEXT_HOURS),
                (ResourceBooking.ends_at > now) | Reservation.status.in_(("arrived", "seated")),
            )
            .order_by(ResourceBooking.starts_at)
        )
    ).all()
    out = []
    for res in resources:
        mine = [(b, r) for b, r in rows if b.resource_id == res.id]
        state, current, reason = "free", None, None
        upcoming = []
        for b, r in mine:
            if r is None:
                if b.starts_at <= now and state == "free":
                    state, reason = "blocked", b.reason
                continue
            if r.status == "held" and r.hold_expires_at and r.hold_expires_at <= now:
                continue
            if r.status in ("arrived", "seated"):
                # People at the table win over anything planned for it.
                if current is None or state != "seated":
                    state, current = r.status, r
            elif r.status == "completed":
                if state == "free" and b.starts_at <= now:
                    state = "turnover"
            elif b.starts_at <= now and current is None:
                state, current = ("held" if r.status == "held" else "booked"), r
            elif r.status in engine.LIVE:
                upcoming.append(r)
        nxt = next((r for r in upcoming if r is not current), None)
        out.append(
            {
                "id": res.id,
                "label": res.label,
                "zone": res.zone,
                "min_capacity": res.min_capacity,
                "max_capacity": res.max_capacity,
                "state": state,
                "current": _party(current, tz) if current else None,
                "next": _party(nxt, tz) if nxt else None,
                "block_reason": reason if state == "blocked" else None,
            }
        )
    return out


async def floor(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID) -> dict[str, Any]:
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    tz = await engine._zone(s, ctx)
    now = datetime.now(UTC)
    resources = await engine._resources(s, ctx, outlet_id)
    return {
        "outlet_id": outlet_id,
        "at": now,
        "timezone": str(tz),
        "plans": await plans_of(s, ctx, outlet_id, resources),
        "tables": await tables_now(s, ctx, resources, tz, now),
        "waitlist": await waiting(uow, ctx, outlet_id),
    }
