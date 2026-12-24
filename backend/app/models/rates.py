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


class BookingRevision(Base):
    """One change of a booking's dates and price (append-only, D112)."""

    __tablename__ = "booking_revisions"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    booking_id: Mapped[uuid.UUID]
    from_version: Mapped[int] = mapped_column(Integer)
    actor_id: Mapped[uuid.UUID | None]
    actor_kind: Mapped[str]
    old_arrival_date: Mapped[date]
    old_departure_date: Mapped[date]
    old_total_minor: Mapped[int] = mapped_column(BigInteger)
    old_price_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    new_arrival_date: Mapped[date]
    new_departure_date: Mapped[date]
    new_total_minor: Mapped[int] = mapped_column(BigInteger)
    new_price_snapshot: Mapped[dict[str, Any]] = mapped_column(JSONB)
    currency: Mapped[str] = mapped_column(CHAR(3))
    created_at: Mapped[datetime] = _created()


class CommissionRule(Base):
    __tablename__ = "commission_rules"
    id: Mapped[uuid.UUID] = _pk()
    scope: Mapped[str]
    scope_key: Mapped[str] = mapped_column(server_default=text("''"))
    rate_bp: Mapped[int] = mapped_column(Integer)
    starts_on: Mapped[date]
    ends_on: Mapped[date | None]
    note: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class CommissionEntry(Base):
    __tablename__ = "commission_entries"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    booking_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    reverses: Mapped[uuid.UUID | None]
    business_date: Mapped[date]
    currency: Mapped[str] = mapped_column(CHAR(3))
    gross_minor: Mapped[int] = mapped_column(BigInteger)
    vat_minor: Mapped[int] = mapped_column(BigInteger)
    levies_minor: Mapped[int] = mapped_column(BigInteger)
    base_minor: Mapped[int] = mapped_column(BigInteger)
    rate_bp: Mapped[int] = mapped_column(Integer)
    commission_minor: Mapped[int] = mapped_column(BigInteger)
    proceeds_minor: Mapped[int] = mapped_column(BigInteger)
    rule_id: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class Promotion(Base):
    __tablename__ = "promotions"
    id: Mapped[uuid.UUID] = _pk()
    property_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(server_default=text("'featured'"))
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    price_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    currency: Mapped[str] = mapped_column(CHAR(3))
    note: Mapped[str | None]
    cancelled_at: Mapped[datetime | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class BookingPaymentAttempt(Base):
    __tablename__ = "booking_payment_attempts"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    booking_id: Mapped[uuid.UUID]
    provider: Mapped[str]
    provider_ref: Mapped[str | None]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    test_mode: Mapped[bool]
    connection_id: Mapped[uuid.UUID | None]  # the property's own account (D121); empty: old test page
    next_check_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    created_at: Mapped[datetime] = _created()
    settled_at: Mapped[datetime | None]


class BookingMoney(Base):
    __tablename__ = "booking_money"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    booking_id: Mapped[uuid.UUID]
    attempt_id: Mapped[uuid.UUID | None]
    kind: Mapped[str]
    reason: Mapped[str]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))
    provider: Mapped[str]
    provider_ref: Mapped[str | None]
    test_mode: Mapped[bool]
    created_at: Mapped[datetime] = _created()
