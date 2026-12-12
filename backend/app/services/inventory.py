"""Availability, rate periods, closures and maintenance blocks, and stay quotes (E2, D103).

Availability is computed, never stored: for each room type and night,
  rooms of that type (not deleted)
  - rooms under a maintenance block that night
  - stays of that type occupying that night (reserved or in house)
and the night is closed when a closure covers the room type or the whole property. A booking
(E4) will lock the room type's row while it checks and creates its stay, so two bookings can
never take the last room together, and there is no counter that can drift from the stays.

Quotes go through app.billing.stay_pricing with the property's rate periods, VAT settings and
the confirmed country charges in force on the arrival date.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import delete, func, insert, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing import stay_pricing as engine
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import Room, RoomType, Stay
from app.models.rates import CountryChargeRow, InventoryBlock, RatePeriod
from app.models.tenancy import Hotel, HotelSettings
from app.services.rooms import money

MAX_RANGE_DAYS = 93
OCCUPYING = ("reserved", "checked_in", "active", "checkout_pending")


def _field_error(field: str, problem: str) -> AppError:
    return AppError(
        "VALIDATION_FAILED",
        problem,
        details={"fields": [{"field": field, "problem": problem, "type": "value_error"}]},
    )


def _check_range(start: date, end: date) -> None:
    if end < start:
        raise _field_error("to", "The end date must not be before the start date.")
    if (end - start).days >= MAX_RANGE_DAYS:
        raise _field_error("to", f"Choose at most {MAX_RANGE_DAYS} days at a time.")


async def _room_type(s: AsyncSession, ctx: TenantContext, room_type_id: uuid.UUID) -> RoomType:
    rt = (
        await s.execute(
            select(RoomType).where(
                RoomType.hotel_id == ctx.hotel_id, RoomType.id == room_type_id, RoomType.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    if rt is None:
        raise AppError("NOT_FOUND")
    return rt


# --- Availability --------------------------------------------------------------------------


@dataclass
class NightCount:
    rooms: int
    booked: int
    blocked: int
    closed: bool

    @property
    def available(self) -> int:
        return 0 if self.closed else max(0, self.rooms - self.booked - self.blocked)


async def counts(
    s: AsyncSession, ctx: TenantContext, start: date, end: date, room_type_ids: list[uuid.UUID] | None = None
) -> dict[uuid.UUID, dict[date, NightCount]]:
    """Per room type, per night from `start` to `end` inclusive."""
    h = ctx.hotel_id
    rooms = (
        await s.execute(
            select(Room.id, Room.room_type_id).where(Room.hotel_id == h, Room.deleted_at.is_(None))
        )
    ).all()
    type_of = {r[0]: r[1] for r in rooms}
    types = room_type_ids or list(
        (
            await s.execute(select(RoomType.id).where(RoomType.hotel_id == h, RoomType.deleted_at.is_(None)))
        ).scalars()
    )
    per_type = {t: sum(1 for x in type_of.values() if x == t) for t in types}
    nights = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    out = {t: {n: NightCount(per_type[t], 0, 0, False) for n in nights} for t in types}

    stays = (
        await s.execute(
            select(Stay.room_id, Stay.arrival_date, Stay.departure_date).where(
                Stay.hotel_id == h,
                Stay.status.in_(OCCUPYING),
                Stay.arrival_date <= end,
                Stay.departure_date > start,
            )
        )
    ).all()
    for room_id, arrival, departure in stays:
        t = type_of.get(room_id)
        if t not in out:
            continue
        for n in nights:
            if arrival <= n < departure:
                out[t][n].booked += 1

    blocks = list(
        (
            await s.execute(
                select(InventoryBlock).where(
                    InventoryBlock.hotel_id == h,
                    InventoryBlock.starts_on <= end,
                    InventoryBlock.ends_on >= start,
                )
            )
        ).scalars()
    )
    for n in nights:
        down = {
            b.room_id
            for b in blocks
            if b.kind == "maintenance" and b.room_id and b.starts_on <= n <= b.ends_on
        }
        for blocked_room in down:
            blocked_type = type_of.get(blocked_room)
            if blocked_type is not None and blocked_type in out:
                out[blocked_type][n].blocked += 1
        for b in blocks:
            if b.kind == "closure" and b.starts_on <= n <= b.ends_on:
                for t in [b.room_type_id] if b.room_type_id else list(out):
                    if t in out:
                        out[t][n].closed = True
    return out


async def calendar(uow: UnitOfWork, ctx: TenantContext, start: date, end: date) -> dict[str, Any]:
    _check_range(start, end)
    s = uow.session
    settings = await _settings(s, ctx)
    types = list(
        (
            await s.execute(
                select(RoomType)
                .where(RoomType.hotel_id == ctx.hotel_id, RoomType.deleted_at.is_(None))
                .order_by(func.lower(RoomType.name))
            )
        ).scalars()
    )
    grid = await counts(s, ctx, start, end, [t.id for t in types])
    periods = await _periods(s, ctx, start, end)
    rows = []
    for t in types:
        nights = []
        for n, c in sorted(grid[t.id].items()):
            p = engine.period_for(periods, n, str(t.id))
            r = engine.restrictions_for(periods, n, str(t.id))
            nights.append(
                {
                    "date": n,
                    "rooms": c.rooms,
                    "booked": c.booked,
                    "blocked": c.blocked,
                    "available": c.available,
                    "closed": c.closed,
                    "rate": money(engine.night_rate(t.base_rate_minor, p), t.currency),
                    "period": p.name if p else None,
                    "min_stay": r.min_stay,
                    "closed_to_arrival": r.closed_to_arrival,
                    "closed_to_departure": r.closed_to_departure,
                }
            )
        rows.append({"id": t.id, "name": t.name, "listed": t.listed, "nights": nights})
    return {"from": start, "to": end, "currency": settings.currency, "room_types": rows}


# --- Rate periods --------------------------------------------------------------------------


async def _periods(s: AsyncSession, ctx: TenantContext, start: date, end: date) -> list[engine.RatePeriod]:
    rows = (
        await s.execute(
            select(RatePeriod).where(
                RatePeriod.hotel_id == ctx.hotel_id, RatePeriod.starts_on <= end, RatePeriod.ends_on >= start
            )
        )
    ).scalars()
    return [
        engine.RatePeriod(
            name=r.name,
            starts_on=r.starts_on,
            ends_on=r.ends_on,
            room_type_id=str(r.room_type_id) if r.room_type_id else None,
            weekdays=r.weekdays,
            rate_minor=r.rate_minor,
            adjust_bp=r.adjust_bp,
            priority=r.priority,
            min_stay=r.min_stay,
            max_stay=r.max_stay,
            closed_to_arrival=r.closed_to_arrival,
            closed_to_departure=r.closed_to_departure,
        )
        for r in rows
    ]


def period_payload(r: RatePeriod, currency: str) -> dict[str, Any]:
    return {
        "id": r.id,
        "room_type_id": r.room_type_id,
        "name": r.name,
        "starts_on": r.starts_on,
        "ends_on": r.ends_on,
        "weekdays": r.weekdays,
        "rate": money(r.rate_minor, currency) if r.rate_minor is not None else None,
        "adjust_bp": r.adjust_bp,
        "priority": r.priority,
        "min_stay": r.min_stay,
        "max_stay": r.max_stay,
        "closed_to_arrival": r.closed_to_arrival,
        "closed_to_departure": r.closed_to_departure,
        "version": r.version,
    }


async def _settings(s: AsyncSession, ctx: TenantContext) -> HotelSettings:
    return (await s.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))).scalar_one()


async def list_periods(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    s = uow.session
    currency = (await _settings(s, ctx)).currency
    rows = (
        await s.execute(
            select(RatePeriod)
            .where(RatePeriod.hotel_id == ctx.hotel_id)
            .order_by(RatePeriod.starts_on, RatePeriod.name)
        )
    ).scalars()
    return [period_payload(r, currency) for r in rows]


def _period_values(body: dict[str, Any], currency: str) -> dict[str, Any]:
    if body["ends_on"] < body["starts_on"]:
        raise _field_error("ends_on", "The last night must not be before the first.")
    rate = body.get("rate")
    if rate is not None:
        if rate["currency"] != currency:
            raise AppError("AMOUNT_INVALID", f"Rates are in {currency}.")
        if body.get("adjust_bp") is not None:
            raise _field_error("adjust_bp", "Set either a rate or an adjustment, not both.")
    if body.get("min_stay") and body.get("max_stay") and body["max_stay"] < body["min_stay"]:
        raise _field_error("max_stay", "The maximum stay must not be shorter than the minimum.")
    return {
        "room_type_id": body.get("room_type_id"),
        "name": body["name"],
        "starts_on": body["starts_on"],
        "ends_on": body["ends_on"],
        "weekdays": body.get("weekdays") or engine.ALL_DAYS,
        "rate_minor": int(rate["amount_minor"]) if rate else None,
        "adjust_bp": body.get("adjust_bp"),
        "priority": body.get("priority") or 0,
        "min_stay": body.get("min_stay"),
        "max_stay": body.get("max_stay"),
        "closed_to_arrival": bool(body.get("closed_to_arrival")),
        "closed_to_departure": bool(body.get("closed_to_departure")),
    }


def _changes_price(values: dict[str, Any]) -> bool:
    return values.get("rate_minor") is not None or values.get("adjust_bp") is not None


async def put_period(
    uow: UnitOfWork,
    ctx: TenantContext,
    period_id: uuid.UUID | None,
    body: dict[str, Any],
    *,
    stepped_up: bool,
) -> dict[str, Any]:
    s = uow.session
    currency = (await _settings(s, ctx)).currency
    values = _period_values(body, currency)
    if values["room_type_id"] is not None:
        await _room_type(s, ctx, values["room_type_id"])
    before = None
    if period_id is not None:
        before = (
            await s.execute(
                select(RatePeriod)
                .where(RatePeriod.hotel_id == ctx.hotel_id, RatePeriod.id == period_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if before is None:
            raise AppError("NOT_FOUND")
    price_before = before is not None and (before.rate_minor is not None or before.adjust_bp is not None)
    if (_changes_price(values) or price_before) and not stepped_up:
        raise AppError("STEP_UP_REQUIRED", "Changing a rate needs your PIN or password.")
    if before is None:
        row = (
            await s.execute(
                insert(RatePeriod)
                .values(hotel_id=ctx.hotel_id, created_by=ctx.actor_id, **values)
                .returning(RatePeriod)
            )
        ).scalar_one()
        action = "rates.period_create"
    else:
        row = (
            await s.execute(
                update(RatePeriod)
                .where(RatePeriod.hotel_id == ctx.hotel_id, RatePeriod.id == period_id)
                .values(**values, version=RatePeriod.version + 1)
                .returning(RatePeriod)
            )
        ).scalar_one()
        action = "rates.period_update"
    await write_audit(
        s,
        ctx,
        action,
        "rate_period",
        row.id,
        old_value=_audit(before) if before else None,
        new_value=_audit(row),
    )
    return period_payload(row, currency)


def _audit(r: RatePeriod) -> dict[str, Any]:
    return {
        "name": r.name,
        "room_type_id": str(r.room_type_id) if r.room_type_id else None,
        "starts_on": str(r.starts_on),
        "ends_on": str(r.ends_on),
        "weekdays": r.weekdays,
        "rate_minor": r.rate_minor,
        "adjust_bp": r.adjust_bp,
        "priority": r.priority,
        "min_stay": r.min_stay,
        "max_stay": r.max_stay,
        "closed_to_arrival": r.closed_to_arrival,
        "closed_to_departure": r.closed_to_departure,
    }


async def delete_period(
    uow: UnitOfWork, ctx: TenantContext, period_id: uuid.UUID, *, stepped_up: bool
) -> None:
    s = uow.session
    row = (
        await s.execute(
            select(RatePeriod).where(RatePeriod.hotel_id == ctx.hotel_id, RatePeriod.id == period_id)
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("NOT_FOUND")
    if (row.rate_minor is not None or row.adjust_bp is not None) and not stepped_up:
        raise AppError("STEP_UP_REQUIRED", "Changing a rate needs your PIN or password.")
    await s.execute(delete(RatePeriod).where(RatePeriod.hotel_id == ctx.hotel_id, RatePeriod.id == period_id))
    await write_audit(s, ctx, "rates.period_delete", "rate_period", period_id, old_value=_audit(row))


# --- Blocks --------------------------------------------------------------------------------


def block_payload(b: InventoryBlock) -> dict[str, Any]:
    return {
        "id": b.id,
        "kind": b.kind,
        "room_type_id": b.room_type_id,
        "room_id": b.room_id,
        "starts_on": b.starts_on,
        "ends_on": b.ends_on,
        "reason": b.reason,
        "created_at": b.created_at,
    }


async def list_blocks(uow: UnitOfWork, ctx: TenantContext, start: date, end: date) -> list[dict[str, Any]]:
    rows = (
        await uow.session.execute(
            select(InventoryBlock)
            .where(
                InventoryBlock.hotel_id == ctx.hotel_id,
                InventoryBlock.starts_on <= end,
                InventoryBlock.ends_on >= start,
            )
            .order_by(InventoryBlock.starts_on)
        )
    ).scalars()
    return [block_payload(b) for b in rows]


async def add_block(uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    s = uow.session
    if body["ends_on"] < body["starts_on"]:
        raise _field_error("ends_on", "The last night must not be before the first.")
    if body["kind"] == "maintenance":
        if not body.get("room_id"):
            raise _field_error("room_id", "Choose the room that is out of order.")
        found = (
            await s.execute(
                select(Room.id).where(
                    Room.hotel_id == ctx.hotel_id, Room.id == body["room_id"], Room.deleted_at.is_(None)
                )
            )
        ).first()
        if found is None:
            raise AppError("NOT_FOUND")
        # A room cannot go out of order under a guest who is booked into it.
        clash = (
            await s.execute(
                select(func.count()).where(
                    Stay.hotel_id == ctx.hotel_id,
                    Stay.room_id == body["room_id"],
                    Stay.status.in_(OCCUPYING),
                    Stay.arrival_date <= body["ends_on"],
                    Stay.departure_date > body["starts_on"],
                )
            )
        ).scalar_one()
        if clash:
            raise AppError(
                "ROOM_OCCUPIED", "A guest is booked into this room on some of these nights. Move them first."
            )
        values = {"room_id": body["room_id"], "room_type_id": None}
    else:
        if body.get("room_type_id"):
            await _room_type(s, ctx, body["room_type_id"])
        values = {"room_type_id": body.get("room_type_id"), "room_id": None}
    row = (
        await s.execute(
            insert(InventoryBlock)
            .values(
                hotel_id=ctx.hotel_id,
                kind=body["kind"],
                starts_on=body["starts_on"],
                ends_on=body["ends_on"],
                reason=body.get("reason"),
                created_by=ctx.actor_id,
                **values,
            )
            .returning(InventoryBlock)
        )
    ).scalar_one()
    await write_audit(
        s,
        ctx,
        f"inventory.{row.kind}",
        "inventory_block",
        row.id,
        new_value={
            k: str(v) if v is not None else None for k, v in block_payload(row).items() if k != "created_at"
        },
    )
    return block_payload(row)


async def delete_block(uow: UnitOfWork, ctx: TenantContext, block_id: uuid.UUID) -> None:
    s = uow.session
    gone = await s.execute(
        delete(InventoryBlock)
        .where(InventoryBlock.hotel_id == ctx.hotel_id, InventoryBlock.id == block_id)
        .returning(InventoryBlock.kind)
    )
    if gone.scalar_one_or_none() is None:
        raise AppError("NOT_FOUND")
    await write_audit(s, ctx, "inventory.release", "inventory_block", block_id)


# --- Quotes --------------------------------------------------------------------------------


async def active_charges(
    s: AsyncSession, country: str, region_code: str | None, on: date, currency: str
) -> list[engine.CountryCharge]:
    rows = (
        await s.execute(
            select(CountryChargeRow).where(
                CountryChargeRow.country == country,
                CountryChargeRow.draft.is_(False),
                CountryChargeRow.starts_on <= on,
                or_(CountryChargeRow.ends_on.is_(None), CountryChargeRow.ends_on >= on),
                or_(CountryChargeRow.region_code.is_(None), CountryChargeRow.region_code == region_code),
            )
        )
    ).scalars()
    return [
        engine.CountryCharge(
            code=r.code,
            name=r.name,
            kind=r.kind,
            rate_bp=r.rate_bp,
            amount_minor=r.amount_minor,
            vat_applies=r.vat_applies,
            collected_for=r.collected_for,
        )
        for r in rows
        # A fixed charge set in another currency is never converted silently.
        if r.kind == "percent" or r.currency == currency
    ]


async def quote(
    s: AsyncSession,
    ctx: TenantContext,
    room_type_id: uuid.UUID,
    arrival: date,
    departure: date,
    adults: int,
    children: int,
) -> tuple[engine.Quote, NightCount | None, RoomType]:
    """The price of a stay and the tightest night's availability (None when the dates are invalid)."""
    rt = await _room_type(s, ctx, room_type_id)
    if (departure - arrival).days > 365:
        raise _field_error("departure", "A stay can be at most 365 nights.")
    hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
    settings = await _settings(s, ctx)
    periods = await _periods(s, ctx, arrival, departure)
    rates = engine.RoomTypeRates(
        id=str(rt.id),
        name=rt.name,
        base_rate_minor=rt.base_rate_minor,
        base_occupancy=rt.base_occupancy,
        extra_adult_minor=rt.extra_adult_minor,
        extra_child_minor=rt.extra_child_minor,
        max_adults=rt.max_adults or rt.capacity,
        max_children=rt.max_children,
        capacity=rt.capacity,
    )
    tax = engine.Tax(
        rate_bp=settings.vat_rate_bp,
        includes_vat=settings.accommodation_rates_include_vat,
        registered=settings.vat_registered,
        label=settings.tax_label,
    )
    charges = await active_charges(
        s, hotel.country, (hotel.address or {}).get("province_code"), arrival, settings.currency
    )
    q = engine.quote_stay(
        room_type=rates,
        arrival=arrival,
        departure=departure,
        adults=adults,
        children=children,
        periods=periods,
        tax=tax,
        charges=charges,
        currency=settings.currency,
    )
    tightest = None
    if departure > arrival:
        grid = (await counts(s, ctx, arrival, departure - timedelta(days=1), [rt.id]))[rt.id]
        tightest = min(grid.values(), key=lambda c: c.available)
    return q, tightest, rt


def quote_payload(q: engine.Quote, tightest: NightCount | None, rt: RoomType) -> dict[str, Any]:
    c = q.currency
    available = tightest.available if tightest else 0
    problems = list(q.problems)
    if tightest is not None and tightest.closed:
        problems.append({"code": "closed", "message": "This room type is closed on some of these nights."})
    elif tightest is not None and available < 1:
        problems.append({"code": "sold_out", "message": "No room of this type is free on every night."})
    return {
        "room_type": {"id": rt.id, "name": rt.name},
        "bookable": not problems,
        "available": available,
        "problems": problems,
        "nights": [
            {
                "date": n["date"],
                "rate": money(n["rate_minor"], c),
                "extra_guests": money(n["extra_guests_minor"], c),
                "total": money(n["gross_minor"], c),
                "period": n["period"],
            }
            for n in q.nights
        ],
        "accommodation": money(q.accommodation_minor, c),
        "charges": [
            {
                "code": x["code"],
                "name": x["name"],
                "amount": money(x["amount_minor"], c),
                "collected_for": x["collected_for"],
            }
            for x in q.charges
        ],
        "vat": money(q.vat_minor, c),
        "total": money(q.total_minor, c),
        "engine": engine.ENGINE,
    }
