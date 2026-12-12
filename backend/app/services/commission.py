"""Marketplace commission, promotions and the accommodation and marketplace dashboards
(E6, E8, D110).

Commission: one accrual per completed marketplace stay (the stay was checked out), computed
from the booking's frozen price snapshot: base = accommodation excluding VAT and excluding
levies (levies are collected for others); commission = base x rate, rounded half up; the
property's proceeds = gross - commission. The rate comes from the most specific rule in force
on the departure date: property, then property type, then country, then the default. Entries
are append-only; a correction is a reversal. The statement is the property's record of what it
owes Diyneco for the month, kept apart from software subscriptions (brief section 13).

Dashboards keep the figures the brief asks to distinguish apart: gross booking value (what
travellers agreed to pay), commission earned (Diyneco's revenue on completed stays) and, for
pay-at-property bookings, no cash held by Diyneco at all.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.audit.writer import write_platform_audit
from app.billing.vat import div_half_up
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.domain import Room, Stay
from app.models.listings import ListingProperty
from app.models.rates import Booking, CommissionEntry, CommissionRule, InventoryBlock, Promotion
from app.models.tenancy import Hotel
from app.services.rooms import money

SCOPE_ORDER = ("property", "property_type", "country", "default")


async def rate_for(s: AsyncSession, hotel: Hotel, on: date) -> tuple[int, uuid.UUID | None]:
    keys = {
        "property": str(hotel.id),
        "property_type": hotel.property_type or "",
        "country": hotel.country,
        "default": "",
    }
    rows = (
        (
            await s.execute(
                select(CommissionRule).where(
                    CommissionRule.starts_on <= on,
                    or_(CommissionRule.ends_on.is_(None), CommissionRule.ends_on >= on),
                )
            )
        )
        .scalars()
        .all()
    )
    for scope in SCOPE_ORDER:
        matching = [r for r in rows if r.scope == scope and r.scope_key == keys[scope]]
        if matching:
            r = max(matching, key=lambda r: r.starts_on)
            return r.rate_bp, r.id
    return 0, None


def breakdown(snapshot: dict[str, Any], rate_bp: int) -> dict[str, int]:
    gross = int(snapshot["total_minor"])
    vat = int(snapshot["vat_minor"])
    levies = sum(int(c["amount_minor"]) for c in snapshot.get("charges", []))
    base = int(snapshot["accommodation_minor"]) - int(snapshot["accommodation_vat_minor"])
    commission = div_half_up(base * rate_bp, 10000)
    return {
        "gross_minor": gross,
        "vat_minor": vat,
        "levies_minor": levies,
        "base_minor": base,
        "rate_bp": rate_bp,
        "commission_minor": commission,
        "proceeds_minor": gross - commission,
    }


async def accrue_completed(sessionmaker: async_sessionmaker[AsyncSession]) -> int:
    """Worker: accrue commission for every checked-out marketplace stay that has none yet and
    mark its booking completed. Idempotent (one accrual per booking, unique index)."""
    async with sessionmaker() as s, s.begin():
        hotels = [r[0] for r in (await s.execute(text("SELECT hotel_id FROM app.hotels_for_jobs()"))).all()]
    n = 0
    for hotel_id in hotels:
        async with sessionmaker() as s, s.begin():
            await set_tenant(s, hotel_id)
            hotel = (await s.execute(select(Hotel).where(Hotel.id == hotel_id))).scalar_one()
            done = select(CommissionEntry.booking_id).where(
                CommissionEntry.hotel_id == hotel_id, CommissionEntry.kind == "accrual"
            )
            rows = (
                (
                    await s.execute(
                        select(Booking)
                        .join(Stay, Stay.id == Booking.stay_id)
                        .where(
                            Booking.hotel_id == hotel_id,
                            Booking.channel == "marketplace",
                            Stay.status == "checked_out",
                            Booking.id.not_in(done),
                        )
                    )
                )
                .scalars()
                .all()
            )
            for b in rows:
                rate, rule = await rate_for(s, hotel, b.departure_date)
                await s.execute(
                    insert(CommissionEntry).values(
                        hotel_id=hotel_id,
                        booking_id=b.id,
                        kind="accrual",
                        business_date=b.departure_date,
                        currency=b.currency,
                        rule_id=rule,
                        **breakdown(b.price_snapshot, rate),
                    )
                )
                if b.status == "confirmed":
                    await s.execute(
                        text("UPDATE app.bookings SET status = 'completed' WHERE id = :b"), {"b": b.id}
                    )
                n += 1
    return n


async def statement(uow: UnitOfWork, ctx: TenantContext, month: date) -> dict[str, Any]:
    start = month.replace(day=1)
    end = (start + timedelta(days=32)).replace(day=1) - timedelta(days=1)
    s = uow.session
    rows = (
        await s.execute(
            select(CommissionEntry, Booking.reference)
            .join(Booking, Booking.id == CommissionEntry.booking_id)
            .where(
                CommissionEntry.hotel_id == ctx.hotel_id, CommissionEntry.business_date.between(start, end)
            )
            .order_by(CommissionEntry.business_date)
        )
    ).all()
    sign = {"accrual": 1, "reversal": -1}
    totals: dict[str, dict[str, int]] = {}
    lines = []
    for e, ref in rows:
        k = sign[e.kind]
        t = totals.setdefault(
            e.currency, {"gross_minor": 0, "commission_minor": 0, "proceeds_minor": 0, "stays": 0}
        )
        t["gross_minor"] += k * e.gross_minor
        t["commission_minor"] += k * e.commission_minor
        t["proceeds_minor"] += k * e.proceeds_minor
        t["stays"] += k
        lines.append(
            {
                "reference": ref,
                "kind": e.kind,
                "date": e.business_date,
                "gross": money(e.gross_minor, e.currency),
                "base": money(e.base_minor, e.currency),
                "rate_bp": e.rate_bp,
                "commission": money(e.commission_minor, e.currency),
                "proceeds": money(e.proceeds_minor, e.currency),
            }
        )
    return {
        "from": start,
        "to": end,
        "lines": lines,
        "totals": [
            {
                "currency": c,
                "stays": t["stays"],
                "gross": money(t["gross_minor"], c),
                "commission": money(t["commission_minor"], c),
                "proceeds": money(t["proceeds_minor"], c),
            }
            for c, t in totals.items()
        ],
    }


# --- Accommodation dashboard (the property) --------------------------------------------------


async def accommodation_kpis(uow: UnitOfWork, ctx: TenantContext, start: date, end: date) -> dict[str, Any]:
    """Occupancy, ADR and RevPAR from posted accommodation revenue and occupied room-nights;
    bookings by channel and cancellations for bookings made in the period."""
    if end < start or (end - start).days > 366:
        raise AppError("VALIDATION_FAILED", "Choose a period of at most a year.")
    s = uow.session
    h = ctx.hotel_id
    nights = (end - start).days + 1
    rooms = int(
        (
            await s.execute(select(func.count()).where(Room.hotel_id == h, Room.deleted_at.is_(None)))
        ).scalar_one()
    )
    blocked = 0
    for b in (
        await s.execute(
            select(InventoryBlock).where(
                InventoryBlock.hotel_id == h,
                InventoryBlock.kind == "maintenance",
                InventoryBlock.starts_on <= end,
                InventoryBlock.ends_on >= start,
            )
        )
    ).scalars():
        blocked += (min(b.ends_on, end) - max(b.starts_on, start)).days + 1
    available = max(0, rooms * nights - blocked)
    occupied = 0
    for a, dep in (
        await s.execute(
            select(Stay.arrival_date, Stay.departure_date).where(
                Stay.hotel_id == h,
                Stay.status.in_(("active", "checked_in", "checkout_pending", "checked_out")),
                Stay.arrival_date <= end,
                Stay.departure_date > start,
                Stay.is_training.is_(False),
            )
        )
    ).all():
        occupied += (min(dep - timedelta(days=1), end) - max(a, start)).days + 1
    revenue_row = (
        await s.execute(
            text(
                "SELECT coalesce(sum(e.amount_minor - e.vat_minor), 0), min(e.currency) "
                "FROM app.folio_entries e "
                "JOIN app.charge_categories c ON c.id = e.category_id "
                "WHERE e.hotel_id = :h AND c.code = 'accommodation' AND e.business_date BETWEEN :a AND :b"
            ),
            {"h": h, "a": start, "b": end},
        )
    ).one()
    revenue, currency = int(revenue_row[0]), revenue_row[1]
    if currency is None:
        currency = (
            await s.execute(text("SELECT currency FROM app.hotel_settings WHERE hotel_id = :h"), {"h": h})
        ).scalar_one()
    by_channel = (
        await s.execute(
            select(
                Booking.channel,
                func.count(),
                func.count().filter(Booking.status == "cancelled"),
                func.coalesce(func.sum(Booking.total_minor), 0),
            )
            .where(Booking.hotel_id == h, func.date(Booking.created_at).between(start, end))
            .group_by(Booking.channel)
        )
    ).all()
    made = sum(r[1] for r in by_channel)
    cancelled = sum(r[2] for r in by_channel)
    return {
        "from": start,
        "to": end,
        "currency": currency,
        "rooms": rooms,
        "available_room_nights": available,
        "occupied_room_nights": occupied,
        "occupancy_pct": round(100 * occupied / available, 1) if available else 0.0,
        "revenue": money(revenue, currency),
        "adr": money(div_half_up(revenue, occupied) if occupied else 0, currency),
        "revpar": money(div_half_up(revenue, available) if available else 0, currency),
        "bookings": made,
        "cancellation_pct": round(100 * cancelled / made, 1) if made else 0.0,
        "channels": [
            {"channel": r[0], "bookings": r[1], "cancelled": r[2], "value": money(int(r[3]), currency)}
            for r in by_channel
        ],
    }


# --- Diyneco staff: rules, promotions, marketplace figures ----------------------------------


def _rule(r: CommissionRule) -> dict[str, Any]:
    return {
        "id": r.id,
        "scope": r.scope,
        "scope_key": r.scope_key,
        "rate_bp": r.rate_bp,
        "starts_on": r.starts_on,
        "ends_on": r.ends_on,
        "note": r.note,
    }


async def rules(uow: UnitOfWork) -> list[dict[str, Any]]:
    rows = (
        await uow.session.execute(
            select(CommissionRule).order_by(CommissionRule.scope, CommissionRule.starts_on)
        )
    ).scalars()
    return [_rule(r) for r in rows]


async def add_rule(uow: UnitOfWork, actor: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    if body["scope"] == "default" and body.get("scope_key"):
        raise AppError("VALIDATION_FAILED", "The default rule has no key.")
    if body["scope"] != "default" and not body.get("scope_key"):
        raise AppError("VALIDATION_FAILED", "Say which property, property type or country this rule is for.")
    r = (
        await uow.session.execute(
            insert(CommissionRule)
            .values(
                scope=body["scope"],
                scope_key=body.get("scope_key") or "",
                rate_bp=body["rate_bp"],
                starts_on=body["starts_on"],
                ends_on=body.get("ends_on"),
                note=body.get("note"),
                created_by=actor["actor_id"],
            )
            .returning(CommissionRule)
        )
    ).scalar_one()
    await write_platform_audit(
        uow.session,
        **actor,
        action="platform.commission_rule",
        entity_type="commission_rule",
        entity_id=r.id,
        new_value={k: str(v) for k, v in _rule(r).items()},
    )
    return _rule(r)


def _promo(p: Promotion, name: str | None) -> dict[str, Any]:
    return {
        "id": p.id,
        "property_id": p.property_id,
        "property_name": name,
        "kind": p.kind,
        "starts_on": p.starts_on,
        "ends_on": p.ends_on,
        "price": money(p.price_minor, p.currency),
        "note": p.note,
        "cancelled": p.cancelled_at is not None,
    }


async def promotions(uow: UnitOfWork) -> list[dict[str, Any]]:
    rows = (
        await uow.session.execute(
            select(Promotion, ListingProperty.name)
            .outerjoin(ListingProperty, ListingProperty.property_id == Promotion.property_id)
            .order_by(Promotion.starts_on.desc())
        )
    ).all()
    return [_promo(p, n) for p, n in rows]


async def add_promotion(uow: UnitOfWork, actor: dict[str, Any], body: dict[str, Any]) -> dict[str, Any]:
    s = uow.session
    listed = (
        await s.execute(
            select(ListingProperty.name).where(ListingProperty.property_id == body["property_id"])
        )
    ).scalar_one_or_none()
    if listed is None:
        # Paid promotion never bypasses verification (brief section 14).
        raise AppError(
            "INVALID_TRANSITION", "Only a verified property that is live in the marketplace can be promoted."
        )
    if body["ends_on"] < body["starts_on"]:
        raise AppError("VALIDATION_FAILED", "The end date must not be before the start date.")
    p = (
        await s.execute(
            insert(Promotion)
            .values(
                property_id=body["property_id"],
                starts_on=body["starts_on"],
                ends_on=body["ends_on"],
                price_minor=int(body["price"]["amount_minor"]),
                currency=body["price"]["currency"],
                note=body.get("note"),
                created_by=actor["actor_id"],
            )
            .returning(Promotion)
        )
    ).scalar_one()
    await write_platform_audit(
        s,
        **actor,
        action="platform.promotion_add",
        entity_type="promotion",
        entity_id=p.id,
        new_value={"property_id": str(p.property_id)},
    )
    return _promo(p, listed)


async def cancel_promotion(uow: UnitOfWork, actor: dict[str, Any], promo_id: uuid.UUID) -> None:
    done = await uow.session.execute(
        update(Promotion)
        .where(Promotion.id == promo_id, Promotion.cancelled_at.is_(None))
        .values(cancelled_at=datetime.now(UTC))
        .returning(Promotion.id)
    )
    if done.first() is None:
        raise AppError("NOT_FOUND")
    await write_platform_audit(
        uow.session, **actor, action="platform.promotion_cancel", entity_type="promotion", entity_id=promo_id
    )


async def featured(uow: UnitOfWork, today: date) -> list[uuid.UUID]:
    """Property ids with a live featured placement (shown labelled "Sponsored")."""
    return list(
        (
            await uow.session.execute(
                select(Promotion.property_id)
                .join(ListingProperty, ListingProperty.property_id == Promotion.property_id)
                .where(
                    Promotion.cancelled_at.is_(None), Promotion.starts_on <= today, Promotion.ends_on >= today
                )
                .distinct()
            )
        ).scalars()
    )


async def marketplace_metrics(uow: UnitOfWork, start: date, end: date) -> dict[str, Any]:
    s = uow.session
    rows = (
        (await s.execute(text("SELECT * FROM app.admin_marketplace_facts(:a, :b)"), {"a": start, "b": end}))
        .mappings()
        .all()
    )
    live = int(
        (
            await s.execute(
                text(
                    "SELECT count(*) FROM app.listing_properties lp JOIN app.markets m "
                    "ON m.country = lp.country AND m.marketplace_status = 'live'"
                )
            )
        ).scalar_one()
    )
    customers = int(
        (await s.execute(text("SELECT count(*) FROM app.customers WHERE status = 'active'"))).scalar_one()
    )
    return {
        "from": start,
        "to": end,
        "live_properties": live,
        "customers": customers,
        "by_currency": [
            {
                "currency": r["currency"],
                "bookings": int(r["bookings"]),
                "cancelled": int(r["cancelled"]),
                "no_shows": int(r["no_shows"]),
                "gross_booking_value": money(int(r["gross_minor"]), r["currency"]),
                "commission_earned": money(int(r["commission_minor"]), r["currency"]),
                "stays_completed": int(r["stays_completed"]),
                "cash_held_by_diyneco": money(0, r["currency"]),
            }
            for r in rows
        ],
    }
