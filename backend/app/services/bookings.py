"""The booking engine (E4, D104).

A booking is the commercial record; the stay it creates is the operational one, so the rack,
check-in, folio, tablet, room service and checkout all work unchanged for every channel.

Creating a booking is one transaction:
  1. lock the room type's row (SELECT ... FOR UPDATE): every booking of that room type waits
     here, so two requests can never both take the last room;
  2. quote with the pricing engine (app.billing.stay_pricing) and refuse on any problem; if the
     caller sent the total it showed the guest and the price has moved, refuse with
     PRICE_CHANGED rather than charge something else;
  3. pick a room of that type free on every night (no occupying stay, no maintenance block);
     none means sold out, even if the per-night counts look free (never overbook);
  4. create the guest, the reserved stay and the booking with frozen price and policy
     snapshots (a database trigger keeps them frozen); write history, audit and an event.
A held booking (status `held`, for online payment in E5) keeps its room until
`hold_expires_at`; the worker then expires it and cancels the stay. Pay-at-property bookings
are confirmed at once (Diyneco handles no traveller money, D101).

Cancellation follows the policy frozen on the booking (CPA s17): the fee is the tier for the
notice given; nothing is charged when the stay cannot be honoured because of the guest's
death or hospitalisation (staff record that reason after seeing evidence); a no-show uses
the no-show fee. For pay-at-property bookings the fee is what the property may claim; no
money moves here.
"""

from __future__ import annotations

import itertools
import secrets
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, or_, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing import booking_pdf
from app.billing.folio import business_date
from app.billing.stay_pricing import Quote
from app.billing.vat import div_half_up
from app.core.currencies import format_minor
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.domain import Room, RoomType, Stay
from app.models.rates import Booking, BookingEvent, BookingRevision, CancellationPolicy, InventoryBlock
from app.models.tenancy import Hotel, HotelSettings
from app.notifications.branding import Brand
from app.realtime.outbox import emit, hotel_channel
from app.services import booking_payments, inventory
from app.services.online_payments.connections import Deps
from app.services.rooms import money
from app.services.stays import create_guest

HOLD_MINUTES = 15
REFERENCE_ALPHABET = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"  # Crockford base32: no I, L, O, U
OCCUPYING = ("reserved", "checked_in", "active", "checkout_pending")
DEFAULT_POLICY = {
    "name": "Standard",
    "tiers": [{"min_days": 7, "fee_bp": 0}],
    "late_fee_bp": 5000,
    "no_show_fee_bp": 10000,
    "non_refundable": False,
}


def _ref() -> str:
    return "DY" + "".join(secrets.choice(REFERENCE_ALPHABET) for _ in range(8))


def _field_error(field: str, problem: str) -> AppError:
    return AppError(
        "VALIDATION_FAILED",
        problem,
        details={"fields": [{"field": field, "problem": problem, "type": "value_error"}]},
    )


# --- Policies ------------------------------------------------------------------------------


def describe_policy(p: dict[str, Any]) -> str:
    """The policy in plain language (CPA s22), shown before booking and frozen with it."""
    parts = []
    for t in sorted(p["tiers"], key=lambda t: -t["min_days"]):
        fee = "free" if t["fee_bp"] == 0 else f"{t['fee_bp'] / 100:g} % of the stay"
        parts.append(
            f"Cancel at least {t['min_days']} day{'s' if t['min_days'] != 1 else ''} before arrival: {fee}."
        )
    closest = min((t["min_days"] for t in p["tiers"]), default=None)
    late = "the whole stay" if p["late_fee_bp"] == 10000 else f"{p['late_fee_bp'] / 100:g} % of the stay"
    parts.append(
        f"Cancel later{f' than {closest} days before arrival' if closest is not None else ''}: {late}."
        if p["late_fee_bp"]
        else "Cancel later: free."
    )
    parts.append(
        "No-show: the whole stay."
        if p["no_show_fee_bp"] == 10000
        else f"No-show: {p['no_show_fee_bp'] / 100:g} % of the stay."
    )
    if p["non_refundable"]:
        parts.insert(0, "Non-refundable rate: cancelling costs the whole stay, except as the law allows.")
    parts.append(
        "Nothing is charged if the stay cannot go ahead because of the guest's death or hospitalisation."
    )
    return " ".join(parts)


def policy_payload(p: CancellationPolicy) -> dict[str, Any]:
    body = {
        "name": p.name,
        "tiers": list(p.tiers),
        "late_fee_bp": p.late_fee_bp,
        "no_show_fee_bp": p.no_show_fee_bp,
        "non_refundable": p.non_refundable,
    }
    return {
        "id": p.id,
        **body,
        "is_default": p.is_default,
        "description": describe_policy(body),
        "version": p.version,
    }


def _check_policy(body: dict[str, Any]) -> dict[str, Any]:
    tiers = sorted(
        ({"min_days": int(t["min_days"]), "fee_bp": int(t["fee_bp"])} for t in body["tiers"]),
        key=lambda t: -t["min_days"],
    )
    if len({t["min_days"] for t in tiers}) != len(tiers):
        raise _field_error("tiers", "Each notice period may appear once.")
    for a, b in itertools.pairwise(tiers):
        if b["fee_bp"] < a["fee_bp"]:
            raise _field_error("tiers", "Shorter notice cannot cost less than longer notice.")
    if tiers and body["late_fee_bp"] < tiers[-1]["fee_bp"]:
        raise _field_error("late_fee_bp", "Cancelling later cannot cost less than with more notice.")
    if body["no_show_fee_bp"] < body["late_fee_bp"]:
        raise _field_error("no_show_fee_bp", "A no-show cannot cost less than a late cancellation.")
    if body.get("non_refundable") and body["late_fee_bp"] != 10000:
        raise _field_error("late_fee_bp", "A non-refundable policy charges the whole stay.")
    return {
        "name": body["name"],
        "tiers": tiers,
        "late_fee_bp": body["late_fee_bp"],
        "no_show_fee_bp": body["no_show_fee_bp"],
        "non_refundable": bool(body.get("non_refundable")),
    }


async def list_policies(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    await _default_policy(uow.session, ctx)
    rows = (
        await uow.session.execute(
            select(CancellationPolicy)
            .where(CancellationPolicy.hotel_id == ctx.hotel_id, CancellationPolicy.archived.is_(False))
            .order_by(CancellationPolicy.is_default.desc(), CancellationPolicy.name)
        )
    ).scalars()
    return [policy_payload(p) for p in rows]


async def _default_policy(s: AsyncSession, ctx: TenantContext) -> CancellationPolicy:
    """The property's default policy, created as 'Standard' the first time it is needed (D104)."""
    found = (
        await s.execute(
            select(CancellationPolicy).where(
                CancellationPolicy.hotel_id == ctx.hotel_id,
                CancellationPolicy.is_default.is_(True),
                CancellationPolicy.archived.is_(False),
            )
        )
    ).scalar_one_or_none()
    if found:
        return found
    return (
        await s.execute(
            insert(CancellationPolicy)
            .values(hotel_id=ctx.hotel_id, is_default=True, **DEFAULT_POLICY)
            .returning(CancellationPolicy)
        )
    ).scalar_one()


async def put_policy(
    uow: UnitOfWork, ctx: TenantContext, policy_id: uuid.UUID | None, body: dict[str, Any]
) -> dict[str, Any]:
    """Editing a policy never changes bookings already made: they carry their own snapshot."""
    s = uow.session
    values = _check_policy(body)
    make_default = bool(body.get("is_default"))
    if make_default:
        await s.execute(
            update(CancellationPolicy)
            .where(CancellationPolicy.hotel_id == ctx.hotel_id, CancellationPolicy.is_default.is_(True))
            .values(is_default=False)
        )
    if policy_id is None:
        row = (
            await s.execute(
                insert(CancellationPolicy)
                .values(hotel_id=ctx.hotel_id, is_default=make_default, **values)
                .returning(CancellationPolicy)
            )
        ).scalar_one()
    else:
        row_ = (
            await s.execute(
                update(CancellationPolicy)
                .where(CancellationPolicy.hotel_id == ctx.hotel_id, CancellationPolicy.id == policy_id)
                .values(
                    **values,
                    **({"is_default": True} if make_default else {}),
                    version=CancellationPolicy.version + 1,
                )
                .returning(CancellationPolicy)
            )
        ).scalar_one_or_none()
        if row_ is None:
            raise AppError("NOT_FOUND")
        row = row_
    await write_audit(
        s,
        ctx,
        "booking.policy_put",
        "cancellation_policy",
        row.id,
        new_value={**values, "is_default": row.is_default},
    )
    return policy_payload(row)


# --- Creating ------------------------------------------------------------------------------


def _check_dates(arrival: date, departure: date, today: date) -> None:
    if arrival < today:
        raise _field_error("arrival", "Check-in cannot be in the past.")
    if departure <= arrival:
        raise _field_error("departure", "Check-out must be after check-in.")
    if (arrival - today).days > 550:
        raise _field_error("arrival", "Bookings open at most 18 months ahead.")


def _average_night(q: Quote) -> int:
    """The folio posts each night from the snapshot; this average is for display."""
    return div_half_up(
        sum(int(n["rate_minor"]) + int(n["extra_guests_minor"]) for n in q.nights), len(q.nights)
    )


async def _free_room(
    s: AsyncSession,
    ctx: TenantContext,
    room_type_id: uuid.UUID,
    arrival: date,
    departure: date,
    moving: Stay | None = None,
) -> Room | None:
    """`moving`: a stay changing its dates. Its own nights do not block it, and it keeps its
    room when that room is free (even if staff had moved the guest to another type)."""
    h = ctx.hotel_id
    busy_stay = select(Stay.room_id).where(
        Stay.hotel_id == h,
        Stay.status.in_(OCCUPYING),
        Stay.arrival_date < departure,
        Stay.departure_date > arrival,
    )
    wanted = Room.room_type_id == room_type_id
    if moving is not None:
        busy_stay = busy_stay.where(Stay.id != moving.id)
        wanted = or_(wanted, Room.id == moving.room_id)
    busy_block = select(InventoryBlock.room_id).where(
        InventoryBlock.hotel_id == h,
        InventoryBlock.kind == "maintenance",
        InventoryBlock.starts_on < departure,
        InventoryBlock.ends_on >= arrival,
    )
    rooms = (
        (
            await s.execute(
                select(Room).where(
                    Room.hotel_id == h,
                    wanted,
                    Room.deleted_at.is_(None),
                    Room.id.not_in(busy_stay),
                    Room.id.not_in(busy_block.where(InventoryBlock.room_id.is_not(None))),
                )
            )
        )
        .scalars()
        .all()
    )
    if not rooms:
        return None
    if moving is not None:
        kept = next((r for r in rooms if r.id == moving.room_id), None)
        if kept is not None:
            return kept
    # Natural order: 2 before 10.
    return sorted(rooms, key=lambda r: (len(r.number), r.number))[0]


async def _policy_for(s: AsyncSession, ctx: TenantContext, policy_id: uuid.UUID | None) -> CancellationPolicy:
    if policy_id is None:
        return await _default_policy(s, ctx)
    policy = (
        await s.execute(
            select(CancellationPolicy).where(
                CancellationPolicy.hotel_id == ctx.hotel_id,
                CancellationPolicy.id == policy_id,
                CancellationPolicy.archived.is_(False),
            )
        )
    ).scalar_one_or_none()
    if policy is None:
        raise AppError("NOT_FOUND", "Unknown cancellation policy.")
    return policy


async def _insert_booking(s: AsyncSession, values: dict[str, Any]) -> Booking:
    """A reference clash is astronomically rare; retry with a new one rather than fail."""
    for _ in range(5):
        ref = _ref()
        if (await s.execute(select(func.count()).where(Booking.reference == ref))).scalar_one():
            continue
        return (
            await s.execute(insert(Booking).values(reference=ref, **values).returning(Booking))
        ).scalar_one()
    raise AppError("SERVICE_UNAVAILABLE")  # pragma: no cover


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
    settings = (
        await s.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    today = business_date(settings.timezone)
    arrival, departure = body["arrival"], body["departure"]
    _check_dates(arrival, departure, today)
    hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
    if hotel.status != "active":
        raise AppError("INVALID_TRANSITION", "This property is not taking bookings.")

    # 1. Serialise every booking of this room type.
    locked = (
        await s.execute(
            select(RoomType.id)
            .where(
                RoomType.hotel_id == ctx.hotel_id,
                RoomType.id == body["room_type_id"],
                RoomType.deleted_at.is_(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if locked is None:
        raise AppError("NOT_FOUND")
    if channel == "marketplace":
        listed = (await s.execute(select(RoomType.listed).where(RoomType.id == locked))).scalar_one()
        if not listed:
            raise AppError("NOT_FOUND")

    # 2. Price it on the server.
    children = body.get("children") or 0
    q, tightest, rt = await inventory.quote(s, ctx, locked, arrival, departure, body["adults"], children)
    payload = inventory.quote_payload(q, tightest, rt)
    if not payload["bookable"]:
        code = (
            "ROOM_NOT_AVAILABLE"
            if any(p["code"] in ("sold_out", "closed") for p in payload["problems"])
            else "VALIDATION_FAILED"
        )
        raise AppError(code, payload["problems"][0]["message"], details={"problems": payload["problems"]})
    expected = body.get("expected_total_minor")
    if expected is not None and int(expected) != q.total_minor:
        raise AppError(
            "PRICE_CHANGED",
            "The price changed since it was shown. Check the new total before booking.",
            details={"total": money(q.total_minor, q.currency)},
        )

    # 3. A room free on every night.
    room = await _free_room(s, ctx, locked, arrival, departure)
    if room is None:
        raise AppError("ROOM_NOT_AVAILABLE", "No room of this type is free on every night.")

    # 4. Policy, guest, stay, booking.
    policy = await _policy_for(s, ctx, body.get("policy_id"))
    policy_snapshot = {
        **{k: v for k, v in policy_payload(policy).items() if k not in ("id", "version", "is_default")}
    }
    guest = await create_guest(
        uow,
        ctx,
        {"name": body["guest_name"], "email": body.get("guest_email"), "phone": body.get("guest_phone")},
    )
    stay = (
        await s.execute(
            insert(Stay)
            .values(
                hotel_id=ctx.hotel_id,
                room_id=room.id,
                guest_id=guest.id,
                arrival_date=arrival,
                departure_date=departure,
                nightly_rate_minor=_average_night(q),
                currency=q.currency,
            )
            .returning(Stay)
        )
    ).scalar_one()
    hold = bool(body.get("hold"))
    status = "held" if hold else "confirmed"
    booking = await _insert_booking(
        s,
        dict(
            hotel_id=ctx.hotel_id,
            channel=channel,
            customer_id=customer_id,
            status=status,
            room_type_id=locked,
            stay_id=stay.id,
            arrival_date=arrival,
            departure_date=departure,
            adults=body["adults"],
            children=children,
            guest_name=body["guest_name"],
            guest_email=str(body["guest_email"]).lower() if body.get("guest_email") else None,
            guest_phone=body.get("guest_phone"),
            special_requests=body.get("special_requests"),
            payment_mode=body.get("payment_mode") or "pay_at_property",
            currency=q.currency,
            total_minor=q.total_minor,
            price_snapshot=q.snapshot(),
            policy_snapshot=policy_snapshot,
            hold_expires_at=datetime.now(UTC) + timedelta(minutes=HOLD_MINUTES) if hold else None,
            created_by=ctx.actor_id if actor_kind == "staff" else None,
        ),
    )
    await s.execute(
        update(Stay).where(Stay.hotel_id == ctx.hotel_id, Stay.id == stay.id).values(booking_id=booking.id)
    )
    await _event(s, ctx, booking, "created", None, status, actor_kind, f"Room {room.number}")
    await write_audit(
        s,
        ctx,
        "booking.create",
        "booking",
        booking.id,
        new_value={
            "reference": booking.reference,
            "channel": channel,
            "status": status,
            "total_minor": q.total_minor,
            "room": room.number,
        },
    )
    await emit(
        s,
        ctx,
        "BOOKING_CREATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"booking_id": str(booking.id), "status": status},
    )
    if status == "confirmed":
        await _confirmation_email(st, uow, ctx, hotel, booking)
    return await payload_for(s, ctx, booking)


async def _event(
    s: AsyncSession,
    ctx: TenantContext,
    b: Booking,
    action: str,
    from_status: str | None,
    to_status: str | None,
    actor_kind: str,
    note: str | None = None,
) -> None:
    await s.execute(
        insert(BookingEvent).values(
            hotel_id=ctx.hotel_id,
            booking_id=b.id,
            actor_id=ctx.actor_id if actor_kind in ("staff", "platform", "customer") else None,
            actor_kind=actor_kind,
            action=action,
            from_status=from_status,
            to_status=to_status,
            note=note,
        )
    )


async def _confirmation_email(
    st: Deps, uow: UnitOfWork, ctx: TenantContext, hotel: Hotel, b: Booking, *, changed: bool = False
) -> None:
    if not b.guest_email:
        return
    total = format_minor(b.total_minor, b.currency)
    lines = [
        f"Your booking at {hotel.name} has new dates."
        if changed
        else f"Your booking at {hotel.name} is confirmed.",
        "",
        f"Reference: {b.reference}",
        f"Check-in: {b.arrival_date}  Check-out: {b.departure_date}",
        f"Guests: {b.adults} adult{'s' if b.adults != 1 else ''}"
        + (f", {b.children} children" if b.children else ""),
        f"Total: {total} (pay at the property)" if b.payment_mode == "pay_at_property" else f"Total: {total}",
        "",
        "Cancellation policy: " + b.policy_snapshot["description"],
        "",
        f"{hotel.name} supplies your stay. Questions: "
        f"{hotel.email or hotel.phone or 'contact the property'}.",
    ]
    await st.mailer.queue(
        uow,
        hotel_id=ctx.hotel_id,
        template="booking_confirmed",
        to=b.guest_email,
        subject=f"Booking {b.reference} {'changed' if changed else 'confirmed'}: {hotel.name}",
        body="\n".join(lines),
        subject_ref={"booking_id": str(b.id)},
        brand=Brand(name=hotel.name),
    )


# --- Reading -------------------------------------------------------------------------------


async def payload_for(s: AsyncSession, ctx: TenantContext, b: Booking) -> dict[str, Any]:
    room = (
        await s.execute(
            select(Room.number, Stay.status)
            .join(Stay, Stay.room_id == Room.id)
            .where(Stay.hotel_id == ctx.hotel_id, Stay.id == b.stay_id)
        )
    ).one_or_none()
    rt_name = (await s.execute(select(RoomType.name).where(RoomType.id == b.room_type_id))).scalar_one()
    c = b.currency
    return {
        "id": b.id,
        "reference": b.reference,
        "channel": b.channel,
        "status": b.status,
        "room_type": {"id": b.room_type_id, "name": rt_name},
        "room": room[0] if room else None,
        "stay_id": b.stay_id,
        "stay_status": room[1] if room else None,
        "arrival_date": b.arrival_date,
        "departure_date": b.departure_date,
        "nights": (b.departure_date - b.arrival_date).days,
        "adults": b.adults,
        "children": b.children,
        "guest_name": b.guest_name,
        "guest_email": b.guest_email,
        "guest_phone": b.guest_phone,
        "special_requests": b.special_requests,
        "payment_mode": b.payment_mode,
        "total": money(b.total_minor, c),
        "price": b.price_snapshot,
        "policy": b.policy_snapshot,
        "hold_expires_at": b.hold_expires_at,
        "cancelled_at": b.cancelled_at,
        "cancel_reason": b.cancel_reason,
        "cancel_reason_code": b.cancel_reason_code,
        "cancellation_fee": money(b.cancellation_fee_minor, c)
        if b.cancellation_fee_minor is not None
        else None,
        "created_at": b.created_at,
        "version": b.version,
        **await booking_payments.summary(s, ctx.hotel_id, b),
    }


async def _get(
    s: AsyncSession, ctx: TenantContext, booking_id: uuid.UUID, *, for_update: bool = False
) -> Booking:
    q = select(Booking).where(Booking.hotel_id == ctx.hotel_id, Booking.id == booking_id)
    if for_update:
        q = q.with_for_update()
    b = (await s.execute(q)).scalar_one_or_none()
    if b is None:
        raise AppError("NOT_FOUND")
    return b


async def get(uow: UnitOfWork, ctx: TenantContext, booking_id: uuid.UUID) -> dict[str, Any]:
    s = uow.session
    b = await _get(s, ctx, booking_id)
    out = await payload_for(s, ctx, b)
    events = (
        await s.execute(
            select(BookingEvent)
            .where(BookingEvent.hotel_id == ctx.hotel_id, BookingEvent.booking_id == b.id)
            .order_by(BookingEvent.created_at)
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
        for e in events
    ]
    return out


async def list_bookings(
    uow: UnitOfWork,
    ctx: TenantContext,
    *,
    status: str | None,
    arriving_from: date | None,
    arriving_to: date | None,
    limit: int,
) -> list[dict[str, Any]]:
    s = uow.session
    q = select(Booking).where(Booking.hotel_id == ctx.hotel_id)
    if status:
        q = q.where(Booking.status == status)
    if arriving_from:
        q = q.where(Booking.arrival_date >= arriving_from)
    if arriving_to:
        q = q.where(Booking.arrival_date <= arriving_to)
    rows = (
        (await s.execute(q.order_by(Booking.arrival_date, Booking.created_at).limit(limit))).scalars().all()
    )
    return [await payload_for(s, ctx, b) for b in rows]


# --- Changing ------------------------------------------------------------------------------


async def _cancel_stay(s: AsyncSession, ctx: TenantContext, b: Booking) -> None:
    stay = (
        await s.execute(
            select(Stay).where(Stay.hotel_id == ctx.hotel_id, Stay.id == b.stay_id).with_for_update()
        )
    ).scalar_one()
    if stay.status != "reserved":
        raise AppError("INVALID_TRANSITION", "The guest has already checked in; check them out instead.")
    await s.execute(
        update(Stay).where(Stay.hotel_id == ctx.hotel_id, Stay.id == stay.id).values(status="cancelled")
    )


async def confirm(
    st: Deps, uow: UnitOfWork, ctx: TenantContext, booking_id: uuid.UUID, actor_kind: str = "staff"
) -> dict[str, Any]:
    s = uow.session
    b = await _get(s, ctx, booking_id, for_update=True)
    if b.status == "confirmed":
        return await payload_for(s, ctx, b)
    if b.status != "held":
        raise AppError("INVALID_TRANSITION", f"A {b.status.replace('_', ' ')} booking cannot be confirmed.")
    if b.hold_expires_at and b.hold_expires_at <= datetime.now(UTC):
        await _expire(s, ctx, b)
        raise AppError("INVALID_TRANSITION", "The hold ran out and the room was released. Book again.")
    b = (
        await s.execute(
            update(Booking)
            .where(Booking.id == b.id)
            .values(status="confirmed", hold_expires_at=None, version=Booking.version + 1)
            .returning(Booking)
        )
    ).scalar_one()
    await _event(s, ctx, b, "confirmed", "held", "confirmed", actor_kind)
    await write_audit(
        s,
        ctx,
        "booking.confirm",
        "booking",
        b.id,
        old_value={"status": "held"},
        new_value={"status": "confirmed"},
    )
    hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
    await _confirmation_email(st, uow, ctx, hotel, b)
    await emit(
        s,
        ctx,
        "BOOKING_UPDATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"booking_id": str(b.id), "status": "confirmed"},
    )
    return await payload_for(s, ctx, b)


def cancellation_fee(
    policy: dict[str, Any], total_minor: int, days_before: int, *, no_show: bool, reason_code: str
) -> int:
    """Pure: the fee the frozen policy allows. Death or hospitalisation is always free (CPA s17)."""
    if reason_code in ("death_or_hospitalisation", "property_request"):
        return 0
    if no_show:
        bp = int(policy["no_show_fee_bp"])
    else:
        bp = int(policy["late_fee_bp"])
        for t in sorted(policy["tiers"], key=lambda t: -int(t["min_days"])):
            if days_before >= int(t["min_days"]):
                bp = int(t["fee_bp"])
                break
    return div_half_up(total_minor * bp, 10000)


async def cancel(
    uow: UnitOfWork,
    ctx: TenantContext,
    booking_id: uuid.UUID,
    reason_code: str,
    reason: str | None,
    actor_kind: str = "staff",
) -> dict[str, Any]:
    s = uow.session
    b = await _get(s, ctx, booking_id, for_update=True)
    if b.status not in ("held", "confirmed"):
        raise AppError("INVALID_TRANSITION", f"A {b.status.replace('_', ' ')} booking cannot be cancelled.")
    if reason_code == "death_or_hospitalisation" and actor_kind != "staff":
        raise AppError("PERMISSION_DENIED", "The property confirms this reason after seeing evidence.")
    if (
        reason_code in ("death_or_hospitalisation", "other", "property_request")
        and not (reason or "").strip()
    ):
        raise AppError("REASON_REQUIRED", "Describe the reason.")
    settings = (
        await s.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    days_before = (b.arrival_date - business_date(settings.timezone)).days
    fee = (
        0
        if b.status == "held"
        else cancellation_fee(
            b.policy_snapshot, b.total_minor, days_before, no_show=False, reason_code=reason_code
        )
    )
    await _cancel_stay(s, ctx, b)
    before = b.status
    b = (
        await s.execute(
            update(Booking)
            .where(Booking.id == b.id)
            .values(
                status="cancelled",
                hold_expires_at=None,
                cancelled_at=datetime.now(UTC),
                cancel_reason=(reason or "").strip() or None,
                cancel_reason_code=reason_code,
                cancellation_fee_minor=fee,
                version=Booking.version + 1,
            )
            .returning(Booking)
        )
    ).scalar_one()
    refund = 0
    if b.payment_mode == "online":
        refund = await booking_payments.refund_on_cancel(
            s, ctx, b, fee, "property_cancelled" if reason_code == "property_request" else "cancellation"
        )
    await _event(
        s, ctx, b, "cancelled", before, "cancelled", actor_kind, f"{reason_code}; fee {fee}; refund {refund}"
    )
    await write_audit(
        s,
        ctx,
        "booking.cancel",
        "booking",
        b.id,
        old_value={"status": before},
        new_value={"status": "cancelled", "fee_minor": fee, "reason_code": reason_code},
        reason=reason,
    )
    await emit(
        s,
        ctx,
        "BOOKING_UPDATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"booking_id": str(b.id), "status": "cancelled"},
    )
    return await payload_for(s, ctx, b)


async def no_show(uow: UnitOfWork, ctx: TenantContext, booking_id: uuid.UUID) -> dict[str, Any]:
    s = uow.session
    b = await _get(s, ctx, booking_id, for_update=True)
    if b.status != "confirmed":
        raise AppError(
            "INVALID_TRANSITION", f"A {b.status.replace('_', ' ')} booking cannot be marked as a no-show."
        )
    settings = (
        await s.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    if business_date(settings.timezone) < b.arrival_date:
        raise AppError("INVALID_TRANSITION", "A guest can only be a no-show from the arrival date.")
    fee = cancellation_fee(b.policy_snapshot, b.total_minor, 0, no_show=True, reason_code="no_show")
    await _cancel_stay(s, ctx, b)
    b = (
        await s.execute(
            update(Booking)
            .where(Booking.id == b.id)
            .values(
                status="no_show",
                cancelled_at=datetime.now(UTC),
                cancel_reason_code="no_show",
                cancellation_fee_minor=fee,
                version=Booking.version + 1,
            )
            .returning(Booking)
        )
    ).scalar_one()
    await _event(s, ctx, b, "no_show", "confirmed", "no_show", "staff", f"fee {fee}")
    await write_audit(s, ctx, "booking.no_show", "booking", b.id, new_value={"fee_minor": fee})
    return await payload_for(s, ctx, b)


# --- Changing dates (D112) -----------------------------------------------------------------


async def _change_plan(
    s: AsyncSession, ctx: TenantContext, booking_id: uuid.UUID, body: dict[str, Any], actor_kind: str
) -> tuple[Booking, Stay, Room, Quote]:
    """Locks, checks and prices a change of dates. The room type is locked before the booking,
    as when booking, so a change can never race a new booking for the last room."""
    found = await _get(s, ctx, booking_id)
    await s.execute(
        select(RoomType.id)
        .where(RoomType.hotel_id == ctx.hotel_id, RoomType.id == found.room_type_id)
        .with_for_update()
    )
    b = await _get(s, ctx, booking_id, for_update=True)
    await s.refresh(b)
    if b.status != "confirmed":
        raise AppError("INVALID_TRANSITION", f"A {b.status.replace('_', ' ')} booking cannot change dates.")
    stay = (
        await s.execute(
            select(Stay).where(Stay.hotel_id == ctx.hotel_id, Stay.id == b.stay_id).with_for_update()
        )
    ).scalar_one()
    if stay.status != "reserved":
        raise AppError("INVALID_TRANSITION", "The guest has already checked in; the dates are fixed.")
    hotel_status = (await s.execute(select(Hotel.status).where(Hotel.id == ctx.hotel_id))).scalar_one()
    if hotel_status != "active":
        raise AppError("INVALID_TRANSITION", "This property is not taking bookings.")
    arrival, departure = body["arrival"], body["departure"]
    settings = (
        await s.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    today = business_date(settings.timezone)
    _check_dates(arrival, departure, today)
    if (arrival, departure) == (b.arrival_date, b.departure_date):
        raise _field_error("arrival", "Choose different dates.")
    if actor_kind == "customer":
        # Otherwise moving a stay far ahead and cancelling it there would dodge the fee.
        fee = cancellation_fee(
            b.policy_snapshot,
            b.total_minor,
            (b.arrival_date - today).days,
            no_show=False,
            reason_code="guest_request",
        )
        if fee:
            raise AppError(
                "INVALID_TRANSITION",
                "Dates can be changed online only while cancelling is free. Contact the property.",
            )

    q, tightest, rt = await inventory.quote(s, ctx, b.room_type_id, arrival, departure, b.adults, b.children)
    # The nightly counts include this very booking, so they cannot say "sold out" here: a room
    # free on every night, ignoring this stay, decides that. Closures and rate rules still apply.
    problems = [p for p in inventory.quote_payload(q, tightest, rt)["problems"] if p["code"] != "sold_out"]
    if problems:
        raise AppError(
            "ROOM_NOT_AVAILABLE" if any(p["code"] == "closed" for p in problems) else "VALIDATION_FAILED",
            problems[0]["message"],
            details={"problems": problems},
        )
    if q.currency != b.currency:
        raise AppError("INVALID_TRANSITION", "The property's currency changed; make a new booking.")
    room = await _free_room(s, ctx, b.room_type_id, arrival, departure, moving=stay)
    if room is None:
        raise AppError("ROOM_NOT_AVAILABLE", "No room of this type is free on every night.")
    if b.payment_mode == "online":
        paid, refunded = await booking_payments.totals(s, ctx.hotel_id, b.id)
        if q.total_minor > paid - refunded:
            raise AppError(
                "INVALID_TRANSITION",
                "The new dates cost more than was paid online. Cancel this booking and book again.",
            )
    return b, stay, room, q


async def change_quote(
    uow: UnitOfWork,
    ctx: TenantContext,
    booking_id: uuid.UUID,
    body: dict[str, Any],
    actor_kind: str = "staff",
) -> dict[str, Any]:
    """What new dates would cost, before anyone agrees to them. Changes nothing."""
    b, _stay, _room, q = await _change_plan(uow.session, ctx, booking_id, body, actor_kind)
    return {
        "arrival_date": body["arrival"],
        "departure_date": body["departure"],
        "nights": len(q.nights),
        "current_total": money(b.total_minor, b.currency),
        "new_total": money(q.total_minor, b.currency),
        "difference": money(q.total_minor - b.total_minor, b.currency),
    }


async def change_dates(
    st: AppState,
    uow: UnitOfWork,
    ctx: TenantContext,
    booking_id: uuid.UUID,
    body: dict[str, Any],
    actor_kind: str = "staff",
) -> dict[str, Any]:
    """Moves a confirmed booking to new dates at today's price for all its nights. The caller
    sends the total it showed; the old price stays in booking_revisions and the policy stays."""
    s = uow.session
    b, stay, room, q = await _change_plan(s, ctx, booking_id, body, actor_kind)
    if int(body["expected_total_minor"]) != q.total_minor:
        raise AppError(
            "PRICE_CHANGED",
            "The price changed since it was shown. Check the new total before changing the dates.",
            details={"total": money(q.total_minor, q.currency)},
        )
    old = {
        "arrival_date": b.arrival_date.isoformat(),
        "departure_date": b.departure_date.isoformat(),
        "total_minor": b.total_minor,
    }
    new = {
        "arrival_date": body["arrival"].isoformat(),
        "departure_date": body["departure"].isoformat(),
        "total_minor": q.total_minor,
        "room": room.number,
    }
    snapshot = q.snapshot()
    await s.execute(
        insert(BookingRevision).values(
            hotel_id=ctx.hotel_id,
            booking_id=b.id,
            from_version=b.version,
            actor_id=ctx.actor_id if actor_kind == "staff" else b.customer_id,
            actor_kind=actor_kind,
            old_arrival_date=b.arrival_date,
            old_departure_date=b.departure_date,
            old_total_minor=b.total_minor,
            old_price_snapshot=b.price_snapshot,
            new_arrival_date=body["arrival"],
            new_departure_date=body["departure"],
            new_total_minor=q.total_minor,
            new_price_snapshot=snapshot,
            currency=b.currency,
        )
    )
    await s.execute(
        update(Stay)
        .where(Stay.hotel_id == ctx.hotel_id, Stay.id == stay.id)
        .values(
            room_id=room.id,
            arrival_date=body["arrival"],
            departure_date=body["departure"],
            nightly_rate_minor=_average_night(q),
            version=Stay.version + 1,
        )
    )
    b = (
        await s.execute(
            update(Booking)
            .where(Booking.hotel_id == ctx.hotel_id, Booking.id == b.id)
            .values(
                arrival_date=body["arrival"],
                departure_date=body["departure"],
                total_minor=q.total_minor,
                price_snapshot=snapshot,
                version=Booking.version + 1,
            )
            .returning(Booking)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    refund = 0
    if b.payment_mode == "online":
        refund = await booking_payments.refund_on_cancel(s, ctx, b, b.total_minor, "adjustment")
    await _event(
        s,
        ctx,
        b,
        "dates_changed",
        "confirmed",
        "confirmed",
        actor_kind,
        f"{old['arrival_date']} to {old['departure_date']} became {new['arrival_date']} to "
        f"{new['departure_date']}; total {old['total_minor']} became {q.total_minor}; refund {refund}",
    )
    await write_audit(s, ctx, "booking.change_dates", "booking", b.id, old_value=old, new_value=new)
    await emit(
        s,
        ctx,
        "BOOKING_UPDATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"booking_id": str(b.id), "status": b.status},
    )
    hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
    await _confirmation_email(st, uow, ctx, hotel, b, changed=True)
    return await payload_for(s, ctx, b)


async def confirmation_pdf(uow: UnitOfWork, ctx: TenantContext, booking_id: uuid.UUID) -> tuple[str, bytes]:
    """The booking's confirmation as a PDF, drawn from the frozen snapshots. Not a tax invoice."""
    s = uow.session
    b = await _get(s, ctx, booking_id)
    if b.status not in ("confirmed", "completed"):
        raise AppError("INVALID_TRANSITION", f"A {b.status.replace('_', ' ')} booking has no confirmation.")
    hotel = (await s.execute(select(Hotel).where(Hotel.id == ctx.hotel_id))).scalar_one()
    view = await payload_for(s, ctx, b)
    return b.reference, booking_pdf.render(
        {
            **view,
            "hotel": {
                "name": hotel.name,
                "address": hotel.address,
                "phone": hotel.phone,
                "email": hotel.email,
            },
        }
    )


async def _expire(s: AsyncSession, ctx: TenantContext, b: Booking) -> None:
    await s.execute(
        update(Stay)
        .where(Stay.hotel_id == ctx.hotel_id, Stay.id == b.stay_id, Stay.status == "reserved")
        .values(status="cancelled")
    )
    await s.execute(
        update(Booking)
        .where(Booking.id == b.id)
        .values(status="expired", hold_expires_at=None, version=Booking.version + 1)
    )
    await _event(s, ctx, b, "expired", "held", "expired", "system", "Hold ran out; room released.")


async def expire_holds(sessionmaker: Any) -> int:
    """Worker: release every hold past its time. Runs per hotel under its own tenant."""
    async with sessionmaker() as s, s.begin():
        hotels = [r[0] for r in (await s.execute(text("SELECT hotel_id FROM app.hotels_for_jobs()"))).all()]
    n = 0
    for hotel_id in hotels:
        ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="worker")
        async with sessionmaker() as s, s.begin():
            await set_tenant(s, hotel_id)
            due = (
                (
                    await s.execute(
                        select(Booking)
                        .where(
                            Booking.hotel_id == hotel_id,
                            Booking.status == "held",
                            Booking.hold_expires_at <= datetime.now(UTC),
                        )
                        .with_for_update(skip_locked=True)
                    )
                )
                .scalars()
                .all()
            )
            for b in due:
                await _expire(s, ctx, b)
                n += 1
    return n
