"""The reservation engine for time-based resources (R1, D115).

Restaurants, bars, venues, spas and activities are outlets of a property. Each has bookable
resources (tables now; rooms, treatment rooms, staff and sessions use the same rows) and rules:
opening hours, a slot interval, a default duration, a turnover buffer, a lead time, how far
ahead, party sizes, whether guests pick their own table and whether each request needs the
business's approval.

A reservation occupies one or more resources from its start to its end plus the buffer
(`resource_bookings`). The database refuses any overlap on a resource (trigger in migration
0050), so the code below only chooses; it can never double book, even under concurrency. When
the chosen table is taken in the meantime, the next suitable one is tried; when none is left
the answer is SLOT_NOT_AVAILABLE.

Times are stored in UTC and entered and shown in the property's time zone (DST included).
Guests who book online must fit the opening hours, lead time, booking window and party sizes;
staff taking phone bookings and walk-ins may book any time.

Statuses: held (kept briefly while a deposit is paid, R2), pending_approval, confirmed,
arrived, seated, completed, cancelled, declined, no_show, expired. Leaving the table (complete)
frees it from that moment; a seated party past its end keeps the table until staff complete
it, so a table is never shown free while people still sit at it.
"""

from __future__ import annotations

import itertools
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.listings import ListingProperty
from app.models.reservations import (
    BookableResource,
    FloorPlan,
    FloorPlanVersion,
    Outlet,
    OutletHours,
    Reservation,
    ReservationEvent,
    ResourceBooking,
)
from app.models.tenancy import Hotel, HotelSettings
from app.notifications.branding import Brand
from app.realtime.outbox import emit, hotel_channel
from app.services.marketplace import _live_property

HOLD_MINUTES = 15
REFERENCE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"
LIVE = ("held", "pending_approval", "confirmed", "arrived", "seated")
TRANSITIONS: dict[str, tuple[str, ...]] = {
    "confirm": ("held", "pending_approval"),
    "decline": ("pending_approval",),
    "arrive": ("confirmed",),
    "seat": ("confirmed", "arrived"),
    "complete": ("arrived", "seated"),
    "cancel": ("held", "pending_approval", "confirmed"),
    "no_show": ("confirmed",),
}
TARGET = {
    "confirm": "confirmed",
    "decline": "declined",
    "arrive": "arrived",
    "seat": "seated",
    "complete": "completed",
    "cancel": "cancelled",
    "no_show": "no_show",
}
RELEASES = {"decline", "cancel", "no_show"}


def _field_error(field: str, problem: str) -> AppError:
    return AppError(
        "VALIDATION_FAILED",
        problem,
        details={"fields": [{"field": field, "problem": problem, "type": "value_error"}]},
    )


def _is_overlap(e: IntegrityError) -> bool:
    orig = e.orig
    code = getattr(orig, "sqlstate", None) or getattr(orig, "pgcode", None)
    if code is None and orig is not None:
        code = getattr(getattr(orig, "__cause__", None), "sqlstate", None)
    return code == "23P01" or "already booked for that time" in str(e)


# --- Settings and lookups ------------------------------------------------------------------


async def _zone(s: AsyncSession, ctx: TenantContext) -> ZoneInfo:
    tz = (
        await s.execute(select(HotelSettings.timezone).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    return ZoneInfo(tz)


async def _outlet(
    s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID, *, published: bool = False
) -> Outlet:
    q = select(Outlet).where(
        Outlet.hotel_id == ctx.hotel_id, Outlet.id == outlet_id, Outlet.deleted_at.is_(None)
    )
    if published:
        q = q.where(Outlet.published.is_(True))
    o = (await s.execute(q)).scalar_one_or_none()
    if o is None:
        raise AppError("NOT_FOUND")
    return o


async def _hours(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID) -> list[OutletHours]:
    return list(
        (
            await s.execute(
                select(OutletHours)
                .where(OutletHours.hotel_id == ctx.hotel_id, OutletHours.outlet_id == outlet_id)
                .order_by(OutletHours.weekday, OutletHours.opens)
            )
        ).scalars()
    )


async def _resources(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID) -> list[BookableResource]:
    return list(
        (
            await s.execute(
                select(BookableResource)
                .where(
                    BookableResource.hotel_id == ctx.hotel_id,
                    BookableResource.outlet_id == outlet_id,
                    BookableResource.deleted_at.is_(None),
                )
                .order_by(BookableResource.sort_order, BookableResource.label)
            )
        ).scalars()
    )


# --- Payloads ------------------------------------------------------------------------------


def outlet_payload(
    o: Outlet, hours: list[OutletHours], resources: list[BookableResource] | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": o.id,
        "kind": o.kind,
        "name": o.name,
        "description": o.description,
        "published": o.published,
        "slot_minutes": o.slot_minutes,
        "duration_minutes": o.duration_minutes,
        "buffer_minutes": o.buffer_minutes,
        "lead_minutes": o.lead_minutes,
        "max_days_ahead": o.max_days_ahead,
        "min_party": o.min_party,
        "max_party": o.max_party,
        "guest_selects_resource": o.guest_selects_resource,
        "requires_approval": o.requires_approval,
        "cancel_free_hours": o.cancel_free_hours,
        "policy_note": o.policy_note,
        "guest_orders": o.guest_orders,
        "hours": [
            {"weekday": h.weekday, "opens": h.opens.strftime("%H:%M"), "closes": h.closes.strftime("%H:%M")}
            for h in hours
        ],
        "version": o.version,
    }
    if resources is not None:
        out["resources"] = [resource_payload(r) for r in resources]
    return out


def resource_payload(r: BookableResource) -> dict[str, Any]:
    return {
        "id": r.id,
        "kind": r.kind,
        "label": r.label,
        "zone": r.zone,
        "min_capacity": r.min_capacity,
        "max_capacity": r.max_capacity,
        "features": list(r.features),
        "online": r.online,
        "sort_order": r.sort_order,
        "version": r.version,
    }


async def payload_for(
    s: AsyncSession, ctx: TenantContext, r: Reservation, *, events: bool = False
) -> dict[str, Any]:
    tz = await _zone(s, ctx)
    outlet = (await s.execute(select(Outlet).where(Outlet.id == r.outlet_id))).scalar_one()
    rows = (
        await s.execute(
            select(BookableResource, ResourceBooking.active, ResourceBooking.created_at)
            .join(ResourceBooking, ResourceBooking.resource_id == BookableResource.id)
            .where(ResourceBooking.hotel_id == ctx.hotel_id, ResourceBooking.reservation_id == r.id)
            .order_by(BookableResource.sort_order, BookableResource.label)
        )
    ).all()
    # The tables it holds now; once released (cancelled, moved away), the last ones it had.
    latest = max((c for _, _, c in rows), default=None)
    held = [x for x, active, _ in rows if active] or [x for x, _, c in rows if c == latest]
    local = r.starts_at.astimezone(tz)
    out: dict[str, Any] = {
        "id": r.id,
        "reference": r.reference,
        "outlet": {"id": outlet.id, "name": outlet.name, "kind": outlet.kind},
        "channel": r.channel,
        "status": r.status,
        "starts_at": r.starts_at,
        "ends_at": r.ends_at,
        "local_date": local.date(),
        "local_time": local.strftime("%H:%M"),
        "timezone": str(tz),
        "party_size": r.party_size,
        "guest_name": r.guest_name,
        "guest_email": r.guest_email,
        "guest_phone": r.guest_phone,
        "occasion": r.occasion,
        "special_requests": r.special_requests,
        "preferences": list(r.preferences),
        "resources": [{"id": x.id, "label": x.label, "zone": x.zone} for x in held],
        "hold_expires_at": r.hold_expires_at,
        "cancelled_at": r.cancelled_at,
        "cancel_reason": r.cancel_reason,
        "free_cancellation_until": r.starts_at - timedelta(hours=outlet.cancel_free_hours),
        "created_at": r.created_at,
        "version": r.version,
        # Seated guests open their table's menu from their own reservation, without the QR code.
        "table_token": held[0].order_token
        if held and r.status == "seated" and outlet.guest_orders != "off"
        else None,
    }
    if events:
        history = (
            await s.execute(
                select(ReservationEvent)
                .where(ReservationEvent.hotel_id == ctx.hotel_id, ReservationEvent.reservation_id == r.id)
                .order_by(ReservationEvent.created_at)
            )
        ).scalars()
        out["events"] = [
            {
                "action": e.action,
                "actor_kind": e.actor_kind,
                "from_status": e.from_status,
                "to_status": e.to_status,
                "note": e.note,
                "at": e.created_at,
            }
            for e in history
        ]
    return out


# --- Outlet setup --------------------------------------------------------------------------


OUTLET_FIELDS = (
    "kind",
    "name",
    "description",
    "published",
    "slot_minutes",
    "duration_minutes",
    "buffer_minutes",
    "lead_minutes",
    "max_days_ahead",
    "min_party",
    "max_party",
    "guest_selects_resource",
    "requires_approval",
    "cancel_free_hours",
    "policy_note",
    "guest_orders",
)


def _check_hours(hours: list[dict[str, Any]]) -> list[tuple[int, time, time]]:
    out = []
    for h in hours:
        opens, closes = h["opens"], h["closes"]
        if closes <= opens:
            raise _field_error(
                "hours", "Closing time must be after opening time (use two periods past midnight)."
            )
        out.append((int(h["weekday"]), opens, closes))
    for day in range(7):
        periods = sorted((o, c) for d, o, c in out if d == day)
        for (_, c1), (o2, _) in itertools.pairwise(periods):
            if o2 < c1:
                raise _field_error("hours", "Opening periods on the same day must not overlap.")
    return out


async def list_outlets(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    s = uow.session
    rows = (
        await s.execute(
            select(Outlet)
            .where(Outlet.hotel_id == ctx.hotel_id, Outlet.deleted_at.is_(None))
            .order_by(Outlet.name)
        )
    ).scalars()
    return [outlet_payload(o, await _hours(s, ctx, o.id), await _resources(s, ctx, o.id)) for o in rows]


async def get_outlet(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID) -> dict[str, Any]:
    s = uow.session
    o = await _outlet(s, ctx, outlet_id)
    return outlet_payload(o, await _hours(s, ctx, o.id), await _resources(s, ctx, o.id))


async def put_outlet(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID | None, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    values = {k: body[k] for k in OUTLET_FIELDS if k in body and body[k] is not None}
    hours = _check_hours(body.get("hours") or []) if body.get("hours") is not None else None
    if values.get("max_party", 1) < values.get("min_party", 1):
        raise _field_error("max_party", "The largest party must not be smaller than the smallest.")
    if outlet_id is None:
        o = (
            await s.execute(insert(Outlet).values(hotel_id=ctx.hotel_id, **values).returning(Outlet))
        ).scalar_one()
        action = "outlet.create"
    else:
        await _outlet(s, ctx, outlet_id)
        o = (
            await s.execute(
                update(Outlet)
                .where(Outlet.hotel_id == ctx.hotel_id, Outlet.id == outlet_id)
                .values(**values, version=Outlet.version + 1)
                .returning(Outlet)
                .execution_options(populate_existing=True)
            )
        ).scalar_one()
        action = "outlet.update"
    if o.max_party < o.min_party:
        raise _field_error("max_party", "The largest party must not be smaller than the smallest.")
    if hours is not None:
        await s.execute(
            delete(OutletHours).where(OutletHours.hotel_id == ctx.hotel_id, OutletHours.outlet_id == o.id)
        )
        if hours:
            await s.execute(
                insert(OutletHours),
                [
                    {"hotel_id": ctx.hotel_id, "outlet_id": o.id, "weekday": d, "opens": op, "closes": cl}
                    for d, op, cl in hours
                ],
            )
    await write_audit(
        s,
        ctx,
        action,
        "outlet",
        o.id,
        new_value={k: str(v) for k, v in values.items()} | {"hours": len(hours or [])},
    )
    return outlet_payload(o, await _hours(s, ctx, o.id), await _resources(s, ctx, o.id))


async def delete_outlet(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID) -> None:
    s = uow.session
    await _outlet(s, ctx, outlet_id)
    upcoming = (
        await s.execute(
            select(Reservation.id).where(
                Reservation.hotel_id == ctx.hotel_id,
                Reservation.outlet_id == outlet_id,
                Reservation.status.in_(LIVE),
                Reservation.ends_at > datetime.now(UTC),
            )
        )
    ).first()
    if upcoming:
        raise AppError(
            "INVALID_TRANSITION", "This outlet has upcoming reservations. Cancel or move them first."
        )
    await s.execute(
        update(Outlet)
        .where(Outlet.hotel_id == ctx.hotel_id, Outlet.id == outlet_id)
        .values(deleted_at=datetime.now(UTC), published=False, version=Outlet.version + 1)
    )
    await write_audit(s, ctx, "outlet.delete", "outlet", outlet_id)


RESOURCE_FIELDS = (
    "kind",
    "label",
    "zone",
    "min_capacity",
    "max_capacity",
    "features",
    "online",
    "sort_order",
)


async def put_resource(
    uow: UnitOfWork,
    ctx: TenantContext,
    outlet_id: uuid.UUID,
    resource_id: uuid.UUID | None,
    body: dict[str, Any],
) -> dict[str, Any]:
    s = uow.session
    await _outlet(s, ctx, outlet_id)
    values = {k: body[k] for k in RESOURCE_FIELDS if k in body and body[k] is not None}
    if "features" in values:
        values["features"] = sorted({f.strip().lower() for f in values["features"] if f.strip()})
    if values.get("min_capacity", 1) > values.get("max_capacity", 1000):
        raise _field_error("max_capacity", "The maximum must not be below the minimum.")
    try:
        async with s.begin_nested():
            if resource_id is None:
                r = (
                    await s.execute(
                        insert(BookableResource)
                        .values(hotel_id=ctx.hotel_id, outlet_id=outlet_id, **values)
                        .returning(BookableResource)
                    )
                ).scalar_one()
            else:
                found = (
                    await s.execute(
                        update(BookableResource)
                        .where(
                            BookableResource.hotel_id == ctx.hotel_id,
                            BookableResource.outlet_id == outlet_id,
                            BookableResource.id == resource_id,
                            BookableResource.deleted_at.is_(None),
                        )
                        .values(**values, version=BookableResource.version + 1)
                        .returning(BookableResource)
                        .execution_options(populate_existing=True)
                    )
                ).scalar_one_or_none()
                if found is None:
                    raise AppError("NOT_FOUND")
                r = found
    except IntegrityError as e:
        raise _field_error("label", "Another table or space here already has this label.") from e
    await write_audit(
        s, ctx, "resource.put", "bookable_resource", r.id, new_value={k: str(v) for k, v in values.items()}
    )
    return resource_payload(r)


async def delete_resource(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, resource_id: uuid.UUID
) -> None:
    s = uow.session
    busy = (
        await s.execute(
            select(ResourceBooking.id)
            .join(Reservation, Reservation.id == ResourceBooking.reservation_id)
            .where(
                ResourceBooking.hotel_id == ctx.hotel_id,
                ResourceBooking.resource_id == resource_id,
                ResourceBooking.active.is_(True),
                Reservation.status.in_(LIVE),
                ResourceBooking.ends_at > datetime.now(UTC),
            )
        )
    ).first()
    if busy:
        raise AppError("INVALID_TRANSITION", "This table has upcoming reservations. Move them first.")
    done = await s.execute(
        update(BookableResource)
        .where(
            BookableResource.hotel_id == ctx.hotel_id,
            BookableResource.outlet_id == outlet_id,
            BookableResource.id == resource_id,
            BookableResource.deleted_at.is_(None),
        )
        .values(deleted_at=datetime.now(UTC), online=False, version=BookableResource.version + 1)
        .returning(BookableResource.id)
    )
    if done.first() is None:
        raise AppError("NOT_FOUND")
    await write_audit(s, ctx, "resource.delete", "bookable_resource", resource_id)


# --- Blocks --------------------------------------------------------------------------------


async def block(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, resource_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    """Takes a table out of service for a time. Refused if a reservation already holds it."""
    s = uow.session
    await _outlet(s, ctx, outlet_id)
    tz = await _zone(s, ctx)
    starts = _at(body["date"], body["starts"], tz)
    ends = (
        _at(body["date"], body["ends"], tz)
        if body["ends"] > body["starts"]
        else _at(body["date"] + timedelta(days=1), body["ends"], tz)
    )
    owned = (
        await s.execute(
            select(BookableResource.id).where(
                BookableResource.hotel_id == ctx.hotel_id,
                BookableResource.outlet_id == outlet_id,
                BookableResource.id == resource_id,
                BookableResource.deleted_at.is_(None),
            )
        )
    ).first()
    if owned is None:
        raise AppError("NOT_FOUND")
    try:
        async with s.begin_nested():
            row = (
                await s.execute(
                    insert(ResourceBooking)
                    .values(
                        hotel_id=ctx.hotel_id,
                        resource_id=resource_id,
                        kind="block",
                        reason=body["reason"],
                        starts_at=starts,
                        ends_at=ends,
                        created_by=ctx.actor_id,
                    )
                    .returning(ResourceBooking)
                )
            ).scalar_one()
    except IntegrityError as e:
        if _is_overlap(e):
            raise AppError(
                "SLOT_NOT_AVAILABLE", "A reservation already holds this table then. Move it first."
            ) from e
        raise
    await write_audit(
        s,
        ctx,
        "resource.block",
        "bookable_resource",
        resource_id,
        new_value={"from": str(starts), "to": str(ends)},
        reason=body["reason"],
    )
    return {
        "id": row.id,
        "resource_id": resource_id,
        "starts_at": starts,
        "ends_at": ends,
        "reason": row.reason,
    }


async def unblock(uow: UnitOfWork, ctx: TenantContext, block_id: uuid.UUID) -> None:
    s = uow.session
    done = await s.execute(
        update(ResourceBooking)
        .where(
            ResourceBooking.hotel_id == ctx.hotel_id,
            ResourceBooking.id == block_id,
            ResourceBooking.kind == "block",
            ResourceBooking.active.is_(True),
        )
        .values(active=False)
        .returning(ResourceBooking.resource_id)
    )
    row = done.first()
    if row is None:
        raise AppError("NOT_FOUND")
    await write_audit(s, ctx, "resource.unblock", "bookable_resource", row[0])


# --- Availability --------------------------------------------------------------------------


def _at(day: date, t: time, tz: ZoneInfo) -> datetime:
    return datetime.combine(day, t, tzinfo=tz).astimezone(UTC)


@dataclass(frozen=True)
class _Busy:
    resource_id: uuid.UUID
    starts: datetime
    ends: datetime


async def _busy(
    s: AsyncSession, ctx: TenantContext, resource_ids: list[uuid.UUID], start: datetime, end: datetime
) -> list[_Busy]:
    """What occupies these resources in the window. Expired holds are free; a party still
    seated past its end keeps the table until staff complete the visit."""
    if not resource_ids:
        return []
    now = datetime.now(UTC)
    rows = (
        await s.execute(
            select(
                ResourceBooking.resource_id,
                ResourceBooking.starts_at,
                ResourceBooking.ends_at,
                Reservation.status,
                Reservation.hold_expires_at,
            )
            .outerjoin(Reservation, Reservation.id == ResourceBooking.reservation_id)
            .where(
                ResourceBooking.hotel_id == ctx.hotel_id,
                ResourceBooking.resource_id.in_(resource_ids),
                ResourceBooking.active.is_(True),
                ResourceBooking.starts_at < end + timedelta(days=1),
                ResourceBooking.ends_at > start - timedelta(days=1),
            )
        )
    ).all()
    out = []
    for rid, s_at, e_at, status, hold in rows:
        if status == "held" and hold is not None and hold <= now:
            continue
        until = now + timedelta(minutes=30) if status == "seated" and e_at < now else e_at
        out.append(_Busy(rid, s_at, until))
    return out


def _free(busy: list[_Busy], rid: uuid.UUID, start: datetime, end: datetime) -> bool:
    return not any(b.resource_id == rid and b.starts < end and start < b.ends for b in busy)


def _fits(r: BookableResource, party: int) -> bool:
    return r.min_capacity <= party <= r.max_capacity


async def availability(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, day: date, party: int, *, public: bool
) -> dict[str, Any]:
    """Every start time on the day with the resources free for the party. Public callers see
    only online resources and only times guests may book; nobody sees who holds a table."""
    s = uow.session
    o = await _outlet(s, ctx, outlet_id, published=public)
    tz = await _zone(s, ctx)
    now = datetime.now(UTC)
    if public:
        _check_party(o, party)
    resources = [r for r in await _resources(s, ctx, o.id) if (r.online or not public) and _fits(r, party)]
    hours = [h for h in await _hours(s, ctx, o.id) if h.weekday == day.weekday()]
    duration = timedelta(minutes=o.duration_minutes)
    buffer = timedelta(minutes=o.buffer_minutes)
    starts: list[datetime] = []
    for h in hours:
        t = _at(day, h.opens, tz)
        last = _at(day, h.closes, tz) - duration
        while t <= last:
            starts.append(t)
            t += timedelta(minutes=o.slot_minutes)
    window_ok = not public or (day - now.astimezone(tz).date()).days <= o.max_days_ahead
    busy = await _busy(s, ctx, [r.id for r in resources], _at(day, time(0), tz), _at(day, time(23, 59), tz))
    slots = []
    for t in starts:
        if public and (t < now + timedelta(minutes=o.lead_minutes) or not window_ok):
            continue
        if not public and t < now - duration:
            continue
        free = [r for r in resources if _free(busy, r.id, t, t + duration + buffer)]
        slot: dict[str, Any] = {
            "time": t.astimezone(tz).strftime("%H:%M"),
            "starts_at": t,
            "available": bool(free),
        }
        if not public or o.guest_selects_resource:
            slot["resources"] = [
                {
                    "id": r.id,
                    "label": r.label,
                    "zone": r.zone,
                    "max_capacity": r.max_capacity,
                    "features": list(r.features),
                }
                for r in free
            ]
        slots.append(slot)
    return {
        "outlet_id": o.id,
        "date": day,
        "party_size": party,
        "timezone": str(tz),
        "guest_selects_resource": o.guest_selects_resource,
        "slots": slots,
    }


def _check_party(o: Outlet, party: int) -> None:
    if party < o.min_party or party > o.max_party:
        raise _field_error(
            "party_size",
            f"Online bookings here are for {o.min_party} to {o.max_party} guests. Call for larger groups.",
        )


# --- Creating ------------------------------------------------------------------------------


async def _check_online_time(
    s: AsyncSession,
    ctx: TenantContext,
    o: Outlet,
    day: date,
    starts: datetime,
    ends: datetime,
    party: int,
    tz: ZoneInfo,
) -> None:
    """Guests booking online keep to the party sizes, lead time, window and opening hours."""
    now = datetime.now(UTC)
    _check_party(o, party)
    if starts < now + timedelta(minutes=o.lead_minutes):
        raise _field_error("time", f"Online bookings close {o.lead_minutes} minutes before the time.")
    if (day - now.astimezone(tz).date()).days > o.max_days_ahead:
        raise _field_error("date", f"Bookings open {o.max_days_ahead} days ahead.")
    opens_ok = any(
        h.weekday == day.weekday() and _at(day, h.opens, tz) <= starts and ends <= _at(day, h.closes, tz)
        for h in await _hours(s, ctx, o.id)
    )
    if not opens_ok:
        raise _field_error("time", "That time is outside the opening hours.")


def _ref() -> str:
    return "DT" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(8))


async def _event(
    s: AsyncSession,
    ctx: TenantContext,
    r: Reservation,
    action: str,
    from_status: str | None,
    to_status: str | None,
    actor_kind: str,
    note: str | None = None,
) -> None:
    await s.execute(
        insert(ReservationEvent).values(
            hotel_id=ctx.hotel_id,
            reservation_id=r.id,
            actor_id=ctx.actor_id if actor_kind == "staff" else None,
            actor_kind=actor_kind,
            action=action,
            from_status=from_status,
            to_status=to_status,
            note=note,
        )
    )


async def _occupy(
    s: AsyncSession,
    ctx: TenantContext,
    r: Reservation,
    candidates: list[list[BookableResource]],
    ends: datetime,
) -> list[BookableResource]:
    """Takes the first candidate set whose resources are all free; the database decides."""
    for chosen in candidates:
        try:
            async with s.begin_nested():
                for res in chosen:
                    await s.execute(
                        insert(ResourceBooking).values(
                            hotel_id=ctx.hotel_id,
                            resource_id=res.id,
                            reservation_id=r.id,
                            kind="reservation",
                            starts_at=r.starts_at,
                            ends_at=ends,
                            created_by=ctx.actor_id,
                        )
                    )
            return chosen
        except IntegrityError as e:
            if not _is_overlap(e):
                raise
    raise AppError("SLOT_NOT_AVAILABLE", "No suitable table is free at that time. Choose another time.")


async def _keep_plan(s: AsyncSession, ctx: TenantContext, r: Reservation, table_id: uuid.UUID) -> None:
    """Remembers the version of the floor plan the table was on when it was booked (D116)."""
    version_id = (
        await s.execute(
            select(FloorPlanVersion.id)
            .join(FloorPlan, FloorPlan.current_version_id == FloorPlanVersion.id)
            .where(
                FloorPlan.hotel_id == ctx.hotel_id,
                FloorPlan.outlet_id == r.outlet_id,
                FloorPlan.deleted_at.is_(None),
                FloorPlanVersion.objects.contains([{"resource_id": str(table_id)}]),
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    if version_id is not None:
        await s.execute(
            update(Reservation).where(Reservation.id == r.id).values(floor_plan_version_id=version_id)
        )


def _candidates(
    resources: list[BookableResource], o: Outlet, body: dict[str, Any], party: int, *, public: bool
) -> list[list[BookableResource]]:
    """The table sets to try, best first: the guest's or staff's choice, else every table that
    seats the party, smallest first, preferred features first."""
    by_id = {r.id: r for r in resources}
    wanted = [uuid.UUID(str(x)) for x in body.get("resource_ids") or []]
    if wanted:
        if public and (not o.guest_selects_resource or len(wanted) != 1):
            raise _field_error("resource_ids", "Choose one table, where the restaurant offers a choice.")
        chosen = [by_id.get(x) for x in wanted]
        if any(c is None or (public and not c.online) for c in chosen):
            raise AppError("NOT_FOUND", "Unknown table.")
        picked = [c for c in chosen if c is not None]
        if sum(c.max_capacity for c in picked) < party:
            raise _field_error("resource_ids", "These tables seat fewer people than the party.")
        if len(picked) == 1 and party < picked[0].min_capacity and public:
            raise _field_error("resource_ids", f"This table is for at least {picked[0].min_capacity} guests.")
        return [picked]
    fitting = sorted(
        (r for r in resources if _fits(r, party) and (r.online or not public)),
        key=lambda r: (r.max_capacity, r.sort_order, r.label),
    )
    prefs = set(body.get("preferences") or [])
    if prefs:
        # Tables with more of the requested features first; size still decides ties.
        fitting.sort(key=lambda r: (-len(prefs & set(r.features)), r.max_capacity, r.sort_order))
    if not fitting:
        raise AppError("SLOT_NOT_AVAILABLE", "No table here seats a party of this size. Call the restaurant.")
    return [[r] for r in fitting]


async def create(
    st: AppState,
    uow: UnitOfWork,
    ctx: TenantContext,
    body: dict[str, Any],
    *,
    channel: str,
    customer_id: uuid.UUID | None = None,
    actor_kind: str = "staff",
) -> dict[str, Any]:
    s = uow.session
    public = actor_kind == "customer"
    o = await _outlet(s, ctx, body["outlet_id"], published=public)
    hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
    if hotel.status != "active":
        raise AppError("INVALID_TRANSITION", "This property is not taking reservations.")
    tz = await _zone(s, ctx)
    now = datetime.now(UTC)
    party = int(body["party_size"])
    starts = _at(body["date"], body["time"], tz)
    minutes = int(body.get("duration_minutes") or 0) if not public else 0
    duration = timedelta(minutes=minutes or o.duration_minutes)
    ends = starts + duration
    occupied_until = ends + timedelta(minutes=o.buffer_minutes)

    if public:
        await _check_online_time(s, ctx, o, body["date"], starts, ends, party, tz)
    elif ends < now - timedelta(hours=12):
        raise _field_error("time", "That time has passed.")

    candidates = _candidates(await _resources(s, ctx, o.id), o, body, party, public=public)

    hold = bool(body.get("hold"))
    status = "held" if hold else ("pending_approval" if (public and o.requires_approval) else "confirmed")
    for _ in range(5):
        ref = _ref()
        if not (await s.execute(select(Reservation.id).where(Reservation.reference == ref))).first():
            break
    r = (
        await s.execute(
            insert(Reservation)
            .values(
                hotel_id=ctx.hotel_id,
                outlet_id=o.id,
                reference=ref,
                channel=channel,
                customer_id=customer_id,
                stay_id=body.get("stay_id"),
                status=status,
                starts_at=starts,
                ends_at=ends,
                party_size=party,
                guest_name=body["guest_name"],
                guest_email=str(body["guest_email"]).lower() if body.get("guest_email") else None,
                guest_phone=body.get("guest_phone"),
                occasion=body.get("occasion"),
                special_requests=body.get("special_requests"),
                preferences=sorted(set(body.get("preferences") or [])),
                hold_expires_at=now + timedelta(minutes=HOLD_MINUTES) if hold else None,
                created_by=ctx.actor_id if actor_kind == "staff" else None,
            )
            .returning(Reservation)
        )
    ).scalar_one()
    taken = await _occupy(s, ctx, r, candidates, occupied_until)
    await _keep_plan(s, ctx, r, taken[0].id)
    await _event(s, ctx, r, "created", None, status, actor_kind, ", ".join(x.label for x in taken))
    await write_audit(
        s,
        ctx,
        "reservation.create",
        "reservation",
        r.id,
        new_value={
            "reference": r.reference,
            "channel": channel,
            "status": status,
            "starts_at": str(starts),
            "party_size": party,
            "resources": [x.label for x in taken],
        },
    )
    await emit(
        s,
        ctx,
        "RESERVATION_CREATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"reservation_id": str(r.id), "status": status},
    )
    await _email(st, uow, ctx, hotel, o, r, "created")
    return await payload_for(s, ctx, r)


# --- Changing ------------------------------------------------------------------------------


async def _get(
    s: AsyncSession, ctx: TenantContext, reservation_id: uuid.UUID, *, lock: bool = False
) -> Reservation:
    q = select(Reservation).where(Reservation.hotel_id == ctx.hotel_id, Reservation.id == reservation_id)
    if lock:
        q = q.with_for_update()
    r = (await s.execute(q)).scalar_one_or_none()
    if r is None:
        raise AppError("NOT_FOUND")
    return r


async def get(uow: UnitOfWork, ctx: TenantContext, reservation_id: uuid.UUID) -> dict[str, Any]:
    return await payload_for(uow.session, ctx, await _get(uow.session, ctx, reservation_id), events=True)


async def list_reservations(
    uow: UnitOfWork, ctx: TenantContext, *, outlet_id: uuid.UUID | None, day: date | None, status: str | None
) -> list[dict[str, Any]]:
    s = uow.session
    q = select(Reservation).where(Reservation.hotel_id == ctx.hotel_id)
    if outlet_id:
        q = q.where(Reservation.outlet_id == outlet_id)
    if day:
        tz = await _zone(s, ctx)
        q = q.where(
            Reservation.starts_at >= _at(day, time(0), tz),
            Reservation.starts_at < _at(day + timedelta(days=1), time(0), tz),
        )
    if status:
        q = q.where(Reservation.status == status)
    rows = (await s.execute(q.order_by(Reservation.starts_at).limit(500))).scalars().all()
    return [await payload_for(s, ctx, r) for r in rows]


async def transition(
    st: AppState,
    uow: UnitOfWork,
    ctx: TenantContext,
    reservation_id: uuid.UUID,
    action: str,
    *,
    reason: str | None = None,
    actor_kind: str = "staff",
) -> dict[str, Any]:
    s = uow.session
    r = await _get(s, ctx, reservation_id, lock=True)
    now = datetime.now(UTC)
    if r.status == "held" and r.hold_expires_at and r.hold_expires_at <= now and action != "cancel":
        await _expire(s, ctx, r)
        raise AppError("INVALID_TRANSITION", "The hold ran out and the table was released. Book again.")
    if r.status not in TRANSITIONS[action]:
        raise AppError(
            "INVALID_TRANSITION",
            f"A {r.status.replace('_', ' ')} reservation cannot be {action.replace('_', '-')}ed.",
        )
    if action == "no_show" and now < r.starts_at:
        raise AppError("INVALID_TRANSITION", "A guest can only be a no-show after the reservation time.")
    if action in ("decline", "cancel") and actor_kind == "staff" and not (reason or "").strip():
        raise AppError("REASON_REQUIRED", "Give the guest a reason.")
    before = r.status
    target = TARGET[action]
    values: dict[str, Any] = {"status": target, "version": Reservation.version + 1}
    if target in ("cancelled", "declined", "no_show"):
        values["cancelled_at"] = now
        values["cancel_reason"] = (reason or "").strip() or None
    if target == "confirmed":
        values["hold_expires_at"] = None
    if before == "held":
        values["hold_expires_at"] = None
    r = (
        await s.execute(
            update(Reservation)
            .where(Reservation.id == r.id)
            .values(**values)
            .returning(Reservation)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    if action in RELEASES:
        await s.execute(
            update(ResourceBooking)
            .where(ResourceBooking.hotel_id == ctx.hotel_id, ResourceBooking.reservation_id == r.id)
            .values(active=False)
        )
    elif action == "complete":
        # The party has left: the table is free from now, after the turnover buffer.
        outlet = (await s.execute(select(Outlet).where(Outlet.id == r.outlet_id))).scalar_one()
        until = max(now, r.starts_at) + timedelta(minutes=outlet.buffer_minutes)
        await s.execute(
            update(ResourceBooking)
            .where(
                ResourceBooking.hotel_id == ctx.hotel_id,
                ResourceBooking.reservation_id == r.id,
                ResourceBooking.ends_at > until,
            )
            .values(ends_at=until)
        )
    late = (
        action == "cancel"
        and actor_kind == "customer"
        and now
        > r.starts_at
        - timedelta(
            hours=(
                await s.execute(select(Outlet.cancel_free_hours).where(Outlet.id == r.outlet_id))
            ).scalar_one()
        )
    )
    await _event(
        s, ctx, r, action, before, target, actor_kind, ("late; " if late else "") + (reason or "") or None
    )
    await write_audit(
        s,
        ctx,
        f"reservation.{action}",
        "reservation",
        r.id,
        old_value={"status": before},
        new_value={"status": target},
        reason=reason,
    )
    await emit(
        s,
        ctx,
        "RESERVATION_UPDATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"reservation_id": str(r.id), "status": target},
    )
    if action in ("confirm", "decline", "cancel"):
        hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
        outlet = (await s.execute(select(Outlet).where(Outlet.id == r.outlet_id))).scalar_one()
        await _email(st, uow, ctx, hotel, outlet, r, action)
    return await payload_for(s, ctx, r)


async def move(
    uow: UnitOfWork,
    ctx: TenantContext,
    reservation_id: uuid.UUID,
    resource_ids: list[uuid.UUID],
    reason: str | None,
) -> dict[str, Any]:
    """Moves a party to other tables (or joins tables) for the rest of its time."""
    s = uow.session
    r = await _get(s, ctx, reservation_id, lock=True)
    if r.status not in ("held", "pending_approval", "confirmed", "arrived", "seated"):
        raise AppError("INVALID_TRANSITION", f"A {r.status.replace('_', ' ')} reservation cannot move.")
    resources = {x.id: x for x in await _resources(s, ctx, r.outlet_id)}
    chosen = [resources.get(x) for x in resource_ids]
    if not chosen or any(c is None for c in chosen):
        raise AppError("NOT_FOUND", "Unknown table.")
    picked = [c for c in chosen if c is not None]
    if sum(c.max_capacity for c in picked) < r.party_size:
        raise _field_error("resource_ids", "These tables seat fewer people than the party.")
    current = (
        (
            await s.execute(
                select(ResourceBooking).where(
                    ResourceBooking.hotel_id == ctx.hotel_id,
                    ResourceBooking.reservation_id == r.id,
                    ResourceBooking.active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    if not current:
        raise AppError("INVALID_TRANSITION", "This reservation holds no table.")
    starts = max(r.starts_at, datetime.now(UTC)) if r.status == "seated" else r.starts_at
    ends = max(b.ends_at for b in current)
    old = sorted(resources[b.resource_id].label for b in current if b.resource_id in resources)
    await s.execute(
        update(ResourceBooking)
        .where(ResourceBooking.hotel_id == ctx.hotel_id, ResourceBooking.reservation_id == r.id)
        .values(active=False)
    )
    try:
        async with s.begin_nested():
            for res in picked:
                await s.execute(
                    insert(ResourceBooking).values(
                        hotel_id=ctx.hotel_id,
                        resource_id=res.id,
                        reservation_id=r.id,
                        kind="reservation",
                        starts_at=starts,
                        ends_at=ends,
                        created_by=ctx.actor_id,
                    )
                )
    except IntegrityError as e:
        if _is_overlap(e):
            raise AppError("SLOT_NOT_AVAILABLE", "That table is taken for part of this time.") from e
        raise
    new = sorted(x.label for x in picked)
    await s.execute(update(Reservation).where(Reservation.id == r.id).values(version=Reservation.version + 1))
    await _event(s, ctx, r, "moved", r.status, r.status, "staff", f"{', '.join(old)} to {', '.join(new)}")
    await write_audit(
        s,
        ctx,
        "reservation.move",
        "reservation",
        r.id,
        old_value={"resources": old},
        new_value={"resources": new},
        reason=reason,
    )
    await emit(
        s,
        ctx,
        "RESERVATION_UPDATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"reservation_id": str(r.id), "status": r.status},
    )
    return await payload_for(s, ctx, await _get(s, ctx, r.id))


async def _expire(s: AsyncSession, ctx: TenantContext, r: Reservation) -> None:
    await s.execute(
        update(ResourceBooking)
        .where(ResourceBooking.hotel_id == ctx.hotel_id, ResourceBooking.reservation_id == r.id)
        .values(active=False)
    )
    await s.execute(
        update(Reservation)
        .where(Reservation.id == r.id)
        .values(status="expired", hold_expires_at=None, version=Reservation.version + 1)
    )
    await _event(s, ctx, r, "expired", "held", "expired", "system", "Hold ran out; table released.")


async def expire_holds(sessionmaker: Any) -> int:
    """Worker: release every reservation hold past its time, per hotel under its tenant."""
    async with sessionmaker() as s, s.begin():
        hotels = [x[0] for x in (await s.execute(text("SELECT hotel_id FROM app.hotels_for_jobs()"))).all()]
    n = 0
    for hotel_id in hotels:
        ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="worker")
        async with sessionmaker() as s, s.begin():
            await set_tenant(s, hotel_id)
            due = (
                (
                    await s.execute(
                        select(Reservation)
                        .where(
                            Reservation.hotel_id == hotel_id,
                            Reservation.status == "held",
                            Reservation.hold_expires_at <= datetime.now(UTC),
                        )
                        .with_for_update(skip_locked=True)
                    )
                )
                .scalars()
                .all()
            )
            for r in due:
                await _expire(s, ctx, r)
                n += 1
    return n


# --- Guest email ---------------------------------------------------------------------------


async def _email(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, hotel: Hotel, o: Outlet, r: Reservation, what: str
) -> None:
    if not r.guest_email:
        return
    tz = await _zone(uow.session, ctx)
    when = r.starts_at.astimezone(tz).strftime("%A %d %B %Y at %H:%M")
    if what == "created" and r.status == "pending_approval":
        head, subject = (
            f"{o.name} has your request and will confirm it shortly.",
            "Reservation request received",
        )
    elif what in ("created", "confirm") and r.status == "confirmed":
        head, subject = f"Your table at {o.name} is confirmed.", "Reservation confirmed"
    elif what == "decline":
        head, subject = f"{o.name} cannot accept your request.", "Reservation not accepted"
    elif what == "cancel":
        head, subject = f"Your reservation at {o.name} is cancelled.", "Reservation cancelled"
    else:
        return
    lines = [
        head,
        "",
        f"Reference: {r.reference}",
        f"When: {when}",
        f"Guests: {r.party_size}",
        f"Where: {o.name}, {hotel.name}",
    ]
    if r.cancel_reason and what in ("decline", "cancel"):
        lines.append(f"Reason: {r.cancel_reason}")
    if what not in {"cancel", "decline"}:
        lines += [
            "",
            f"Free cancellation until {o.cancel_free_hours} hours before."
            + (f" {o.policy_note}" if o.policy_note else ""),
        ]
    lines += ["", f"Questions: {hotel.email or hotel.phone or 'contact the venue'}."]
    await st.mailer.queue(
        uow,
        hotel_id=ctx.hotel_id,
        template=f"reservation_{what}",
        to=r.guest_email,
        subject=f"{subject}: {o.name} ({r.reference})",
        body="\n".join(lines),
        subject_ref={"reservation_id": str(r.id), "what": what},
        brand=Brand(name=hotel.name),
    )


# --- Travellers (marketplace) --------------------------------------------------------------


async def _in_property(s: AsyncSession, slug: str) -> TenantContext:
    p = await _live_property(s, slug)
    await set_tenant(s, p.property_id)
    return TenantContext(
        hotel_id=p.property_id, actor_type="system", actor_id=None, actor_label="marketplace"
    )


async def public_outlets(uow: UnitOfWork, slug: str) -> list[dict[str, Any]]:
    """Published restaurants, venues and spas of a live, verified property."""
    s = uow.session
    ctx = await _in_property(s, slug)
    rows = (
        (
            await s.execute(
                select(Outlet)
                .where(
                    Outlet.hotel_id == ctx.hotel_id, Outlet.published.is_(True), Outlet.deleted_at.is_(None)
                )
                .order_by(Outlet.name)
            )
        )
        .scalars()
        .all()
    )
    out = []
    for o in rows:
        p = outlet_payload(o, await _hours(s, ctx, o.id))
        out.append(p)
    await set_tenant(s, None)
    return out


async def public_availability(
    uow: UnitOfWork, slug: str, outlet_id: uuid.UUID, day: date, party: int
) -> dict[str, Any]:
    s = uow.session
    ctx = await _in_property(s, slug)
    result = await availability(uow, ctx, outlet_id, day, party, public=True)
    await set_tenant(s, None)
    return result


def _traveller_view(p: dict[str, Any], slug: str | None, property_name: str | None) -> dict[str, Any]:
    keep = (
        "reference",
        "outlet",
        "status",
        "starts_at",
        "ends_at",
        "local_date",
        "local_time",
        "timezone",
        "party_size",
        "occasion",
        "special_requests",
        "preferences",
        "resources",
        "cancelled_at",
        "cancel_reason",
        "free_cancellation_until",
        "created_at",
        "table_token",
    )
    out = {k: p[k] for k in keep}
    out["resources"] = [{"label": x["label"], "zone": x["zone"]} for x in p["resources"]]
    out["property"] = {"slug": slug, "name": property_name} if slug else None
    return out


async def customer_create(
    st: AppState, uow: UnitOfWork, customer: Any, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    ctx = await _in_property(s, body["slug"])
    payload = await create(
        st,
        uow,
        ctx,
        {
            **body,
            "guest_name": body.get("guest_name") or customer.name,
            "guest_email": customer.email,
            "guest_phone": body.get("guest_phone") or customer.phone,
            "hold": False,
        },
        channel="marketplace",
        customer_id=customer.id,
        actor_kind="customer",
    )
    await set_tenant(s, None)
    _slug, name = await _property_slug(s, ctx.hotel_id)
    return _traveller_view(payload, body["slug"], name)


async def _property_slug(s: AsyncSession, hotel_id: uuid.UUID) -> tuple[str | None, str | None]:
    row = (
        await s.execute(
            select(ListingProperty.slug, ListingProperty.name).where(ListingProperty.property_id == hotel_id)
        )
    ).first()
    return (row[0], row[1]) if row else (None, None)


async def my_reservations(uow: UnitOfWork, customer_id: uuid.UUID) -> list[dict[str, Any]]:
    s = uow.session
    refs = (
        await s.execute(text("SELECT * FROM app.customer_reservation_refs(:c)"), {"c": customer_id})
    ).all()
    out = []
    for hotel_id, reservation_id, _starts in sorted(refs, key=lambda x: x[2], reverse=True)[:100]:
        ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller")
        await set_tenant(s, hotel_id)
        p = await payload_for(s, ctx, await _get(s, ctx, reservation_id))
        await set_tenant(s, None)
        slug, name = await _property_slug(s, hotel_id)
        out.append(_traveller_view(p, slug, name))
    return out


async def cancel_mine(
    st: AppState, uow: UnitOfWork, customer_id: uuid.UUID, reference: str
) -> dict[str, Any]:
    s = uow.session
    row = (
        await s.execute(
            text("SELECT hotel_id, reservation_id FROM app.customer_reservation_by_reference(:c, :r)"),
            {"c": customer_id, "r": reference},
        )
    ).first()
    if row is None:
        raise AppError("NOT_FOUND")
    hotel_id, reservation_id = row
    ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller")
    await set_tenant(s, hotel_id)
    p = await transition(st, uow, ctx, reservation_id, "cancel", actor_kind="customer")
    await set_tenant(s, None)
    slug, name = await _property_slug(s, hotel_id)
    return _traveller_view(p, slug, name)
