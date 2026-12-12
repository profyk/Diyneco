"""Rates, inventory blocks and country charges (migration 0041, DECISIONS D103)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.models.base import (
    CHAR,
    JSONB,
    Base,
    BigInteger,
    Integer,
    Mapped,
    SmallInteger,
    date,
    datetime,
    mapped_column,
    uuid,
)
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated
from app.models.base import version as _version


class RatePeriod(Base):
    __tablename__ = "rate_periods"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    room_type_id: Mapped[uuid.UUID | None]
    name: Mapped[str]
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    weekdays: Mapped[int] = mapped_column(SmallInteger, server_default=text("127"))
    rate_minor: Mapped[int | None] = mapped_column(BigInteger)
    adjust_bp: Mapped[int | None] = mapped_column(Integer)
    priority: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    min_stay: Mapped[int | None] = mapped_column(SmallInteger)
    max_stay: Mapped[int | None] = mapped_column(SmallInteger)
    closed_to_arrival: Mapped[bool] = mapped_column(server_default=text("false"))
    closed_to_departure: Mapped[bool] = mapped_column(server_default=text("false"))
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class InventoryBlock(Base):
    __tablename__ = "inventory_blocks"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    room_type_id: Mapped[uuid.UUID | None]
    room_id: Mapped[uuid.UUID | None]
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    reason: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class CountryChargeRow(Base):
    __tablename__ = "country_charges"
    id: Mapped[uuid.UUID] = _pk()
    country: Mapped[str] = mapped_column(CHAR(2))
    region_code: Mapped[str | None]
    code: Mapped[str]
    name: Mapped[str]
    kind: Mapped[str]
    rate_bp: Mapped[int | None] = mapped_column(Integer)
    amount_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str | None] = mapped_column(CHAR(3))
    vat_applies: Mapped[bool] = mapped_column(server_default=text("false"))
    collected_for: Mapped[str | None]
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]
    draft: Mapped[bool] = mapped_column(server_default=text("true"))
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class CancellationPolicy(Base):
    __tablename__ = "cancellation_policies"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    name: Mapped[str]
    tiers: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'"))
    late_fee_bp: Mapped[int] = mapped_column(Integer)
    no_show_fee_bp: Mapped[int] = mapped_column(Integer)
    non_refundable: Mapped[bool] = mapped_column(server_default=text("false"))
    is_default: Mapped[bool] = mapped_column(server_default=text("false"))
    archived: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class Booking(Base):
    __tablename__ = "bookings"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    reference: Mapped[str]
    channel: Mapped[str]
    customer_id: Mapped[uuid.UUID | None]
    status: Mapped[str]
    room_type_id: Mapped[uuid.UUID]
    stay_id: Mapped[uuid.UUID]
    arrival_date: Mapped[date]
    departure_date: Mapped[date]
    adults: Mapped[int] = mapped_column(SmallInteger)
    children: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    guest_name: Mapped[str]
    guest_email: Mapped[str | None]
    guest_phone: Mapped[str | None]
    special_requests: Mapped[str | None]
    payment_mode: Mapped[str]
    currency: Mapped[str] = mapped_column(CHAR(3))
    total_minor: Mapped[int] = mapped_column(BigInteger)
    price_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    policy_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    hold_expires_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None]
    cancel_reason_code: Mapped[str | None]
    cancellation_fee_minor: Mapped[int | None] = mapped_column(BigInteger)
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class BookingEvent(Base):
    __tablename__ = "booking_events"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    booking_id: Mapped[uuid.UUID]
    actor_id: Mapped[uuid.UUID | None]
    actor_kind: Mapped[str]
    action: Mapped[str]
    from_status: Mapped[str | None]
    to_status: Mapped[str | None]
    note: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
