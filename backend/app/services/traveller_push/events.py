"""Hotel events that a traveller should hear about (D123). Runs inside the worker's outbox drain,
so an event becomes a notification exactly once: both commit together or neither does."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import set_tenant
from app.models.domain import Order, ServiceRequest
from app.models.online_payments import GuestPayment
from app.models.phones import StayPhone
from app.models.rates import Booking
from app.models.reservations import Reservation
from app.models.tenancy import Hotel
from app.services.traveller_push.inbox import notify

log = logging.getLogger("diyneco.push")

# Older than this (the worker was down): it still shows in the app, but interrupts nobody.
FRESH = timedelta(minutes=30)

ORDER = {
    "ORDER_ACCEPTED": "order_accepted",
    "ORDER_PREPARING": "order_preparing",
    "ORDER_DELIVERING": "order_on_its_way",
    "ORDER_DELIVERED": "order_delivered",
    "ORDER_DECLINED": "order_declined",
    "ORDER_CANCELLED": "order_cancelled",
}
REQUEST = {"in_progress": "request_in_progress", "done": "request_done"}
BOOKING = {"confirmed": "booking_confirmed", "cancelled": "booking_cancelled"}
RESERVATION = {
    "confirmed": "reservation_confirmed",
    "declined": "reservation_declined",
    "cancelled": "reservation_cancelled",
}
WANTED = {
    *ORDER,
    "REQUEST_UPDATED",
    "STAY_CHECKED_IN",
    "BOOKING_CREATED",
    "BOOKING_UPDATED",
    "RESERVATION_CREATED",
    "RESERVATION_UPDATED",
    "ONLINE_PAYMENT_RECEIVED",
}


async def _who(s: AsyncSession, hotel_id: uuid.UUID, e: Any) -> tuple[str, str, list[uuid.UUID]] | None:
    """(kind, where it opens in the app, travellers) or nothing to tell."""
    type_, data = e["type"], e["payload"] or {}

    async def owner(model: Any, field: str) -> list[uuid.UUID]:
        q = select(model.customer_id).where(
            model.hotel_id == hotel_id, model.id == uuid.UUID(str(data[field]))
        )
        found = (await s.execute(q)).scalar_one_or_none()
        return [found] if found else []

    # A restaurant bill's kitchen events use the same names but carry no order_id.
    if type_ in ORDER and "order_id" in data:
        return ORDER[type_], "/my-stay", await owner(Order, "order_id")
    if type_ == "REQUEST_UPDATED" and data.get("status") in REQUEST:
        return REQUEST[data["status"]], "/my-stay", await owner(ServiceRequest, "request_id")
    if type_.startswith("BOOKING_") and data.get("status") in BOOKING:
        return BOOKING[data["status"]], "/account", await owner(Booking, "booking_id")
    if type_.startswith("RESERVATION_") and data.get("status") in RESERVATION:
        return RESERVATION[data["status"]], "/account", await owner(Reservation, "reservation_id")
    if type_ == "ONLINE_PAYMENT_RECEIVED":
        link = "/my-stay" if data.get("purpose") == "stay" else "/account"
        return "payment_received", link, await owner(GuestPayment, "payment_id")
    if type_ == "STAY_CHECKED_IN":
        stay_id = uuid.UUID(str(data["stay_id"]))
        booked = select(Booking.customer_id).where(
            Booking.hotel_id == hotel_id, Booking.stay_id == stay_id, Booking.customer_id.is_not(None)
        )
        joined = select(StayPhone.customer_id).where(
            StayPhone.hotel_id == hotel_id, StayPhone.stay_id == stay_id, StayPhone.removed_at.is_(None)
        )
        people = {*(await s.execute(booked)).scalars(), *(await s.execute(joined)).scalars()}
        return "stay_checked_in", "/my-stay", sorted((x for x in people if x), key=str)
    return None


async def enqueue(s: AsyncSession, events: list[Any], now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    told = 0
    wanted = [e for e in events if e["hotel_id"] is not None and e["type"] in WANTED]
    for hotel_id in sorted({e["hotel_id"] for e in wanted}, key=str):
        await set_tenant(s, hotel_id)
        name = (await s.execute(select(Hotel.name).where(Hotel.id == hotel_id))).scalar_one()
        for e in (e for e in wanted if e["hotel_id"] == hotel_id):
            found = await _who(s, hotel_id, e)
            if found is None:
                continue
            kind, link, people = found
            for customer_id in people:
                told += await notify(
                    s,
                    customer_id,
                    kind,
                    key=f"event:{e['id']}",
                    link=link,
                    property_name=name,
                    push=e["created_at"] > now - FRESH,
                )
    return told
