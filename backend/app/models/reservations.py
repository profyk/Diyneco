"""Reservations for tables, venues, spas and activities (migration 0050, DECISIONS D115)."""

from __future__ import annotations

from sqlalchemy import text

from app.models.base import (
    ARRAY,
    Base,
    Integer,
    Mapped,
    SmallInteger,
    Text,
    datetime,
    mapped_column,
    time,
    uuid,
)
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated
from app.models.base import version as _version


class Outlet(Base):
    __tablename__ = "outlets"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    name: Mapped[str]
    description: Mapped[str | None]
    published: Mapped[bool] = mapped_column(server_default=text("false"))
    slot_minutes: Mapped[int] = mapped_column(SmallInteger, server_default=text("15"))
    duration_minutes: Mapped[int] = mapped_column(SmallInteger, server_default=text("90"))
    buffer_minutes: Mapped[int] = mapped_column(SmallInteger, server_default=text("15"))
    lead_minutes: Mapped[int] = mapped_column(SmallInteger, server_default=text("60"))
    max_days_ahead: Mapped[int] = mapped_column(SmallInteger, server_default=text("60"))
    min_party: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    max_party: Mapped[int] = mapped_column(SmallInteger, server_default=text("8"))
    guest_selects_resource: Mapped[bool] = mapped_column(server_default=text("false"))
    requires_approval: Mapped[bool] = mapped_column(server_default=text("false"))
    cancel_free_hours: Mapped[int] = mapped_column(SmallInteger, server_default=text("2"))
    policy_note: Mapped[str | None]
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class OutletHours(Base):
    __tablename__ = "outlet_hours"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    outlet_id: Mapped[uuid.UUID]
    weekday: Mapped[int] = mapped_column(SmallInteger)
    opens: Mapped[time]
    closes: Mapped[time]


class BookableResource(Base):
    __tablename__ = "bookable_resources"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    outlet_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    label: Mapped[str]
    zone: Mapped[str | None]
    min_capacity: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    max_capacity: Mapped[int] = mapped_column(SmallInteger)
    features: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    online: Mapped[bool] = mapped_column(server_default=text("true"))
    sort_order: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class Reservation(Base):
    __tablename__ = "reservations"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    outlet_id: Mapped[uuid.UUID]
    reference: Mapped[str]
    channel: Mapped[str]
    customer_id: Mapped[uuid.UUID | None]
    stay_id: Mapped[uuid.UUID | None]
    status: Mapped[str]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    party_size: Mapped[int] = mapped_column(SmallInteger)
    guest_name: Mapped[str]
    guest_email: Mapped[str | None]
    guest_phone: Mapped[str | None]
    occasion: Mapped[str | None]
    special_requests: Mapped[str | None]
    preferences: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    hold_expires_at: Mapped[datetime | None]
    cancelled_at: Mapped[datetime | None]
    cancel_reason: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class ResourceBooking(Base):
    __tablename__ = "resource_bookings"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    resource_id: Mapped[uuid.UUID]
    reservation_id: Mapped[uuid.UUID | None]
    kind: Mapped[str]
    reason: Mapped[str | None]
    starts_at: Mapped[datetime]
    ends_at: Mapped[datetime]
    active: Mapped[bool] = mapped_column(server_default=text("true"))
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class ReservationEvent(Base):
    __tablename__ = "reservation_events"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    reservation_id: Mapped[uuid.UUID]
    actor_id: Mapped[uuid.UUID | None]
    actor_kind: Mapped[str]
    action: Mapped[str]
    from_status: Mapped[str | None]
    to_status: Mapped[str | None]
    note: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
