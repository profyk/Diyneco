"""Traveller service emails sent by the worker (D109): a reminder two days before check-in and
a review request the day after checkout, each once per booking (recorded as a booking event),
only for marketplace bookings, and only if the traveller has not switched them off."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import UnitOfWork, set_tenant
from app.models.care import Review
from app.models.customers import Customer
from app.models.domain import Stay
from app.models.rates import Booking, BookingEvent
from app.models.tenancy import Hotel, HotelSettings
from app.notifications.branding import Brand
from app.notifications.email import Mailer

REMIND_DAYS_BEFORE = 2


def _reminder(hotel: Hotel, b: Booking) -> str:
    contact = hotel.phone or hotel.email or "see your booking"
    return (
        f"Your stay at {hotel.name} starts on {b.arrival_date}.\n\n"
        f"Reference: {b.reference}\nCheck-out: {b.departure_date}\n\n"
        f"The property: {contact}.\n\n"
        "You can switch these reminders off in your Diyneco account."
    )


def _review_request(hotel: Hotel) -> str:
    return (
        f"Thank you for staying at {hotel.name}. "
        "Your review helps other travellers and the property.\n\n"
        "Only guests who stayed can review, so every review on Diyneco is real.\n\n"
        "You can switch these emails off in your Diyneco account."
    )


async def _done(s: AsyncSession, booking_id: Any, action: str) -> bool:
    """Whether this email went out for the booking as it stands: a change of dates (D112)
    starts afresh, so the reminder follows the new arrival."""
    moved = (
        await s.execute(
            select(func.max(BookingEvent.created_at)).where(
                BookingEvent.booking_id == booking_id, BookingEvent.action == "dates_changed"
            )
        )
    ).scalar_one()
    q = select(BookingEvent.id).where(BookingEvent.booking_id == booking_id, BookingEvent.action == action)
    if moved is not None:
        q = q.where(BookingEvent.created_at > moved)
    return (await s.execute(q)).first() is not None


async def run(
    sessionmaker: async_sessionmaker[AsyncSession],
    mailer: Mailer,
    site_url: str | None,
    now: datetime | None = None,
) -> int:
    now = now or datetime.now(UTC)
    async with sessionmaker() as s, s.begin():
        hotels = [r[0] for r in (await s.execute(text("SELECT hotel_id FROM app.hotels_for_jobs()"))).all()]
    sent = 0
    for hotel_id in hotels:
        async with sessionmaker() as s:
            uow = UnitOfWork(session=s, sessionmaker=sessionmaker)
            async with s.begin():
                await set_tenant(s, hotel_id)
                hotel = (await s.execute(select(Hotel).where(Hotel.id == hotel_id))).scalar_one()
                # The hotel's own calendar day: in UTC it is still yesterday after local midnight.
                tz = (
                    await s.execute(select(HotelSettings.timezone).where(HotelSettings.hotel_id == hotel_id))
                ).scalar_one()
                today = now.astimezone(ZoneInfo(tz)).date()
                due = (
                    (
                        await s.execute(
                            select(Booking).where(
                                Booking.hotel_id == hotel_id,
                                Booking.channel == "marketplace",
                                Booking.customer_id.is_not(None),
                                Booking.status == "confirmed",
                                Booking.arrival_date == today + timedelta(days=REMIND_DAYS_BEFORE),
                            )
                        )
                    )
                    .scalars()
                    .all()
                )
                for b in due:
                    c = (
                        await s.execute(select(Customer).where(Customer.id == b.customer_id))
                    ).scalar_one_or_none()
                    if (
                        c is None
                        or c.status != "active"
                        or not c.notify_reminders
                        or await _done(s, b.id, "reminder_sent")
                    ):
                        continue
                    await mailer.queue(
                        uow,
                        hotel_id=hotel_id,
                        template="booking_reminder",
                        to=c.email,
                        subject=f"See you soon at {hotel.name}",
                        body=_reminder(hotel, b),
                        subject_ref={"booking_id": str(b.id)},
                        brand=Brand(name=hotel.name),
                    )
                    await s.execute(
                        insert(BookingEvent).values(
                            hotel_id=hotel_id, booking_id=b.id, actor_kind="system", action="reminder_sent"
                        )
                    )
                    sent += 1
                stayed = (
                    await s.execute(
                        select(Booking, Stay.checked_out_at)
                        .join(Stay, Stay.id == Booking.stay_id)
                        .where(
                            Booking.hotel_id == hotel_id,
                            Booking.channel == "marketplace",
                            Booking.customer_id.is_not(None),
                            Stay.status == "checked_out",
                            Stay.checked_out_at >= now - timedelta(days=3),
                            Stay.checked_out_at <= now - timedelta(hours=12),
                        )
                    )
                ).all()
                for b, _out in stayed:
                    c = (
                        await s.execute(select(Customer).where(Customer.id == b.customer_id))
                    ).scalar_one_or_none()
                    if (
                        c is None
                        or c.status != "active"
                        or not c.notify_review_requests
                        or await _done(s, b.id, "review_requested")
                    ):
                        continue
                    if (await s.execute(select(Review.id).where(Review.booking_id == b.id))).first():
                        continue
                    link = f"{site_url.rstrip('/')}/account" if site_url else None
                    await mailer.queue(
                        uow,
                        hotel_id=hotel_id,
                        template="review_request",
                        to=c.email,
                        subject=f"How was {hotel.name}?",
                        body=_review_request(hotel),
                        subject_ref={"booking_id": str(b.id)},
                        brand=Brand(name=hotel.name),
                        action=("Write a review", link) if link else None,
                    )
                    await s.execute(
                        insert(BookingEvent).values(
                            hotel_id=hotel_id, booking_id=b.id, actor_kind="system", action="review_requested"
                        )
                    )
                    sent += 1
            await uow.run_after_commit()
    return sent
