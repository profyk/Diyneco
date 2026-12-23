"""A guest's own phone beside the room tablet (D118).

Tablet and phone are two windows on one stay: the same menu, orders, requests and bill, read and
written by the same services. A traveller reaches a stay in one of two ways: they booked it, or
they typed the short-lived code shown on the room's tablet (walk-ins, companions). Everything is
checked against the stay on every call, so when the stay is checked out, or moves room, both
screens change together and a phone can never reach the next guest's stay.

Check-in and checkout are asked for on the phone and completed at reception, which has to see
the guest's ID and any last charges.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.exc import IntegrityError

from app.audit.writer import write_audit
from app.billing.folio import business_date
from app.core import crypto
from app.core.errors import AppError
from app.core.qr import qr_svg
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.customers import Customer
from app.models.domain import Stay
from app.models.phones import StayPhone, StayPhoneCode
from app.realtime.outbox import emit, hotel_channel
from app.repositories.hotels import HotelRepository
from app.repositories.rooms import RoomRepository
from app.repositories.stays import StayRepository
from app.services import gratuity
from app.services.pricing import money

CODE_LIFE = timedelta(minutes=5)
ALPHABET = "23456789ABCDEFGHJKMNPQRSTUVWXYZ"  # nothing that looks like something else
CODE_LENGTH = 8
MAX_PHONES = 8


def _ctx(hotel_id: uuid.UUID, customer_id: uuid.UUID) -> TenantContext:
    return TenantContext(
        hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label=f"traveller:{customer_id}"
    )


def _hash(st: AppState, code: str) -> bytes:
    return crypto.sha256(f"stay-phone:{code}:{st.settings.pairing_code_pepper}")


# --- The room tablet: show a code, see and remove phones -----------------------------------


async def new_code(st: AppState, uow: UnitOfWork, ctx: TenantContext, stay: Stay) -> dict[str, Any]:
    settings = await HotelRepository(uow.session, ctx).get_settings()
    if settings is None or not settings.guest_phones_enabled:
        raise AppError("INVALID_TRANSITION", "This property does not use guests' phones.")
    s = uow.session
    now = datetime.now(UTC)
    # Only the newest code works.
    await s.execute(
        update(StayPhoneCode)
        .where(
            StayPhoneCode.hotel_id == ctx.hotel_id,
            StayPhoneCode.stay_id == stay.id,
            StayPhoneCode.used_at.is_(None),
        )
        .values(expires_at=now)
    )
    code = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
    s.add(
        StayPhoneCode(
            hotel_id=ctx.hotel_id, stay_id=stay.id, code_hash=_hash(st, code), expires_at=now + CODE_LIFE
        )
    )
    await s.flush()
    # The code sits after '#', so it is never sent to, or logged by, a web server.
    url = f"{(st.settings.marketplace_url or 'http://localhost:3007').rstrip('/')}/my-stay#code={code}"
    return {
        "code": f"{code[:4]} {code[4:]}",
        "url": url,
        "qr_svg": qr_svg(url),
        "expires_in": int(CODE_LIFE.total_seconds()),
    }


async def phones(uow: UnitOfWork, ctx: TenantContext, stay: Stay) -> list[dict[str, Any]]:
    """First names only: the tablet is a shared screen."""
    rows = await uow.session.execute(
        select(StayPhone.id, Customer.name, StayPhone.joined_at)
        .join(Customer, Customer.id == StayPhone.customer_id)
        .where(
            StayPhone.hotel_id == ctx.hotel_id, StayPhone.stay_id == stay.id, StayPhone.removed_at.is_(None)
        )
        .order_by(StayPhone.joined_at)
    )
    return [{"id": i, "name": n.split()[0], "joined_at": at} for i, n, at in rows]


async def remove_phone(uow: UnitOfWork, ctx: TenantContext, stay: Stay, phone_id: uuid.UUID) -> None:
    await _remove(uow, ctx, stay, StayPhone.id == phone_id)


async def leave(uow: UnitOfWork, ctx: TenantContext, stay: Stay, customer_id: uuid.UUID) -> None:
    await _remove(uow, ctx, stay, StayPhone.customer_id == customer_id)


async def _remove(uow: UnitOfWork, ctx: TenantContext, stay: Stay, which: Any) -> None:
    removed = (
        await uow.session.execute(
            update(StayPhone)
            .where(
                StayPhone.hotel_id == ctx.hotel_id,
                StayPhone.stay_id == stay.id,
                StayPhone.removed_at.is_(None),
                which,
            )
            .values(removed_at=datetime.now(UTC))
            .returning(StayPhone.id)
        )
    ).scalar_one_or_none()
    if removed is None:
        raise AppError("NOT_FOUND")
    await write_audit(uow.session, ctx, "stay.phone_removed", "stay", stay.id)
    await _tell_tablet(uow, ctx, stay)


async def _tell_tablet(uow: UnitOfWork, ctx: TenantContext, stay: Stay) -> None:
    await emit(
        uow.session,
        ctx,
        "STAY_PHONES_CHANGED",
        [hotel_channel(ctx.hotel_id, f"room:{stay.room_id}")],
        {"stay_id": str(stay.id)},
    )


# --- The phone -----------------------------------------------------------------------------


async def join(st: AppState, uow: UnitOfWork, customer_id: uuid.UUID, code: str) -> uuid.UUID:
    s = uow.session
    digest = _hash(st, "".join(code.split()).upper())
    found = (
        await s.execute(text("SELECT hotel_id, stay_id FROM app.stay_of_phone_code(:h)"), {"h": digest})
    ).first()
    wrong = AppError("NOT_FOUND", "That code is not right or has expired. Ask the tablet for a new one.")
    if found is None:
        raise wrong
    ctx = _ctx(found[0], customer_id)
    await set_tenant(s, ctx.hotel_id)
    used = (
        await s.execute(
            update(StayPhoneCode)
            .where(
                StayPhoneCode.hotel_id == ctx.hotel_id,
                StayPhoneCode.code_hash == digest,
                StayPhoneCode.used_at.is_(None),
            )
            .values(used_at=datetime.now(UTC))
            .returning(StayPhoneCode.id)
        )
    ).scalar_one_or_none()
    stay = await StayRepository(s, ctx).stay(found[1])
    if used is None or stay is None:  # someone else used it a moment ago
        raise wrong
    await _require_enabled(uow, ctx)
    if len(await phones(uow, ctx, stay)) >= MAX_PHONES:
        raise AppError("INVALID_TRANSITION", f"{MAX_PHONES} phones already use this stay. Remove one first.")
    try:
        async with s.begin_nested():
            s.add(StayPhone(hotel_id=ctx.hotel_id, stay_id=stay.id, customer_id=customer_id))
            await s.flush()
    except IntegrityError:
        return stay.id  # this phone was already linked
    await write_audit(s, ctx, "stay.phone_joined", "stay", stay.id)
    await _tell_tablet(uow, ctx, stay)
    return stay.id


async def _require_enabled(uow: UnitOfWork, ctx: TenantContext) -> Any:
    settings = await HotelRepository(uow.session, ctx).get_settings()
    if settings is None or not settings.guest_phones_enabled:
        raise AppError("NOT_FOUND")
    return settings


async def _live(uow: UnitOfWork, customer_id: uuid.UUID) -> list[Any]:
    return list(
        (
            await uow.session.execute(
                text("SELECT hotel_id, stay_id, booked FROM app.customer_live_stays(:c)"), {"c": customer_id}
            )
        ).all()
    )


async def my_stays(uow: UnitOfWork, customer_id: uuid.UUID) -> list[dict[str, Any]]:
    out = []
    for hotel_id, stay_id, booked in await _live(uow, customer_id):
        ctx = _ctx(hotel_id, customer_id)
        await set_tenant(uow.session, hotel_id)
        stay = await StayRepository(uow.session, ctx).stay(stay_id)
        view = await _view(uow, ctx, stay, booked) if stay else None
        await set_tenant(uow.session, None)
        if view is not None:
            out.append(view)
    return sorted(out, key=lambda v: (v["state"] == "upcoming", v["arrival_date"]))


async def _view(uow: UnitOfWork, ctx: TenantContext, stay: Stay, booked: bool) -> dict[str, Any] | None:
    repo = HotelRepository(uow.session, ctx)
    hotel, settings = await repo.get(), await repo.get_settings()
    if hotel is None or settings is None or not settings.guest_phones_enabled or hotel.status != "active":
        return None
    today = business_date(settings.timezone)
    active = stay.status == "active"
    if stay.status == "reserved" and stay.departure_date <= today:
        return None
    room = await RoomRepository(uow.session, ctx).get(stay.room_id) if active else None
    return {
        "id": stay.id,
        "hotel": hotel.name,
        "locale": settings.locale,
        "timezone": settings.timezone,
        "state": {"reserved": "upcoming", "active": "in_house"}.get(stay.status, "leaving"),
        "room": room.number if room else None,  # known once reception has handed over the room
        "arrival_date": stay.arrival_date,
        "departure_date": stay.departure_date,
        "checkout_time": settings.checkout_time.strftime("%H:%M"),
        "can_check_in": stay.status == "reserved" and stay.arrival_date <= today,
        "check_in_requested_at": stay.check_in_requested_at if stay.status == "reserved" else None,
        "check_out_requested_at": stay.check_out_requested_at,
        "ordering_enabled": active and settings.room_charging_enabled and not stay.charges_blocked,
        "booked_by_me": booked,
        "tip_offer": money(stay.tip_offer_minor, stay.currency) if stay.tip_offer_minor else None,
        "tips": (await gratuity.rule(uow.session, ctx, "extras")).payload(),
    }


async def enter(
    uow: UnitOfWork, customer_id: uuid.UUID, stay_id: uuid.UUID, *, active: bool = True
) -> tuple[TenantContext, Stay]:
    """Opens the tenant of one of the traveller's live stays; any other stay is not found."""
    row = next((r for r in await _live(uow, customer_id) if r[1] == stay_id), None)
    if row is None:
        raise AppError("NOT_FOUND", "This stay has ended, or is not yours.")
    ctx = _ctx(row[0], customer_id)
    await set_tenant(uow.session, ctx.hotel_id)
    await _require_enabled(uow, ctx)
    hotel = await HotelRepository(uow.session, ctx).get()
    if hotel is None or hotel.status != "active":
        raise AppError("HOTEL_SUSPENDED", "Service is unavailable right now. Please contact reception.")
    stay = await StayRepository(uow.session, ctx).stay(stay_id)
    if stay is None:
        raise AppError("NOT_FOUND")
    if active and stay.status != "active":
        raise AppError("NO_ACTIVE_STAY", "This opens once reception has checked you in.")
    return ctx, stay


async def ask(
    uow: UnitOfWork, customer_id: uuid.UUID, stay_id: uuid.UUID, what: str, wanted: bool
) -> dict[str, Any]:
    """`what` is check_in or check_out. Asking twice keeps the first time; it can be taken back."""
    check_in = what == "check_in"
    ctx, stay = await enter(uow, customer_id, stay_id, active=not check_in)
    if check_in:
        settings = await _require_enabled(uow, ctx)
        if stay.status != "reserved":
            raise AppError("INVALID_TRANSITION", "You are already checked in.")
        if stay.arrival_date > business_date(settings.timezone):
            raise AppError("INVALID_TRANSITION", "Check-in opens on the day you arrive.")
    column = f"{what}_requested_at"
    if (getattr(stay, column) is not None) != wanted:
        stay = await StayRepository(uow.session, ctx).update_stay(
            stay.id, {column: datetime.now(UTC) if wanted else None}
        )
        await write_audit(
            uow.session, ctx, f"stay.{what}_requested", "stay", stay.id, new_value={"requested": wanted}
        )
        await emit(
            uow.session,
            ctx,
            f"{what.upper()}_REQUESTED",
            [hotel_channel(ctx.hotel_id, "ops")],
            {"stay_id": str(stay.id), "requested": wanted},
        )
    booked = next((r[2] for r in await _live(uow, customer_id) if r[1] == stay_id), False)
    view = await _view(uow, ctx, stay, booked)
    if view is None:
        raise AppError("NOT_FOUND")
    return view


async def offer_tip(
    uow: UnitOfWork, customer_id: uuid.UUID, stay_id: uuid.UUID, tip: dict[str, Any] | None
) -> dict[str, Any]:
    """The tip a guest would like to leave for the team. Reception takes it with the payment."""
    ctx, stay = await enter(uow, customer_id, stay_id)
    if tip is not None and tip["currency"] != stay.currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the bill's currency.")
    stay = await StayRepository(uow.session, ctx).update_stay(
        stay.id, {"tip_offer_minor": (tip["amount_minor"] or None) if tip else None}
    )
    await write_audit(
        uow.session, ctx, "stay.tip_offered", "stay", stay.id, new_value={"tip_minor": stay.tip_offer_minor}
    )
    booked = next((r[2] for r in await _live(uow, customer_id) if r[1] == stay_id), False)
    view = await _view(uow, ctx, stay, booked)
    if view is None:
        raise AppError("NOT_FOUND")
    return view
