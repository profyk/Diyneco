"""Parties waiting for a table (D116)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.reservations import WaitlistEntry
from app.services import reservations as engine

OPEN = ("waiting", "notified")
WAIT_ACTIONS: dict[str, tuple[tuple[str, ...], str]] = {
    "notify": (("waiting",), "notified"),
    "leave": (OPEN, "left"),
    "cancel": (OPEN, "cancelled"),
}


def _entry_payload(e: WaitlistEntry, now: datetime) -> dict[str, Any]:
    until = e.closed_at or now
    return {
        "id": e.id,
        "outlet_id": e.outlet_id,
        "guest_name": e.guest_name,
        "guest_phone": e.guest_phone,
        "party_size": e.party_size,
        "quoted_minutes": e.quoted_minutes,
        "preferences": list(e.preferences),
        "note": e.note,
        "status": e.status,
        "reservation_id": e.reservation_id,
        "waited_minutes": max(0, int((until - e.created_at).total_seconds() // 60)),
        "notified_at": e.notified_at,
        "created_at": e.created_at,
        "version": e.version,
    }


async def lock_entry(s: AsyncSession, ctx: TenantContext, entry_id: uuid.UUID) -> WaitlistEntry:
    e = (
        await s.execute(
            select(WaitlistEntry)
            .where(WaitlistEntry.hotel_id == ctx.hotel_id, WaitlistEntry.id == entry_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if e is None:
        raise AppError("NOT_FOUND")
    return e


async def waiting(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID) -> list[dict[str, Any]]:
    """Parties still waiting, longest first."""
    rows = (
        await uow.session.execute(
            select(WaitlistEntry)
            .where(
                WaitlistEntry.hotel_id == ctx.hotel_id,
                WaitlistEntry.outlet_id == outlet_id,
                WaitlistEntry.status.in_(OPEN),
            )
            .order_by(WaitlistEntry.created_at)
            .limit(200)
        )
    ).scalars()
    now = datetime.now(UTC)
    return [_entry_payload(e, now) for e in rows]


async def add_waiting(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    e = (
        await s.execute(
            insert(WaitlistEntry)
            .values(
                hotel_id=ctx.hotel_id,
                outlet_id=outlet_id,
                guest_name=body["guest_name"],
                guest_phone=body.get("guest_phone"),
                party_size=body["party_size"],
                quoted_minutes=body.get("quoted_minutes"),
                preferences=sorted(set(body.get("preferences") or [])),
                note=body.get("note"),
                created_by=ctx.actor_id,
            )
            .returning(WaitlistEntry)
        )
    ).scalar_one()
    await write_audit(s, ctx, "waitlist.add", "waitlist_entry", e.id, new_value={"party_size": e.party_size})
    return _entry_payload(e, datetime.now(UTC))


async def act_waiting(
    uow: UnitOfWork, ctx: TenantContext, entry_id: uuid.UUID, action: str
) -> dict[str, Any]:
    """notify (staff called the party), leave (they gave up) or cancel (added by mistake)."""
    s = uow.session
    e = await lock_entry(s, ctx, entry_id)
    allowed, target = WAIT_ACTIONS[action]
    if e.status not in allowed:
        raise AppError("INVALID_TRANSITION", f"This party is already {e.status}.")
    now = datetime.now(UTC)
    before = e.status
    stamp = {"notified_at": now} if target == "notified" else {"closed_at": now}
    e = (
        await s.execute(
            update(WaitlistEntry)
            .where(WaitlistEntry.hotel_id == ctx.hotel_id, WaitlistEntry.id == entry_id)
            .values(status=target, version=WaitlistEntry.version + 1, **stamp)
            .returning(WaitlistEntry)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    await write_audit(
        s,
        ctx,
        f"waitlist.{action}",
        "waitlist_entry",
        e.id,
        old_value={"status": before},
        new_value={"status": target},
    )
    return _entry_payload(e, now)
