"""Outlets, tables and reservations (D115)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.common import StrictModel

Phone = Annotated[str, StringConstraints(pattern=r"^\+[0-9]{6,15}$")]
OutletKind = Literal["restaurant", "bar", "venue", "spa", "activity", "coworking"]
ResourceKind = Literal["table", "room", "desk", "treatment_room", "staff", "equipment", "session"]
Status = Literal[
    "held",
    "pending_approval",
    "confirmed",
    "arrived",
    "seated",
    "completed",
    "cancelled",
    "declined",
    "no_show",
    "expired",
]
Small = Annotated[int, Field(ge=0, le=10080, strict=True)]
Tag = Annotated[str, StringConstraints(min_length=1, max_length=30, pattern=r"^[a-zA-Z0-9 _-]+$")]


class HoursIn(StrictModel):
    weekday: Annotated[int, Field(ge=0, le=6, strict=True)]
    opens: time
    closes: time


class OutletIn(StrictModel):
    kind: OutletKind
    name: Annotated[str, StringConstraints(min_length=2, max_length=80)]
    description: Annotated[str, StringConstraints(max_length=2000)] | None = None
    published: bool | None = None
    slot_minutes: Literal[5, 10, 15, 20, 30, 60] | None = None
    duration_minutes: Annotated[int, Field(ge=15, le=1440, strict=True)] | None = None
    buffer_minutes: Annotated[int, Field(ge=0, le=240, strict=True)] | None = None
    lead_minutes: Small | None = None
    max_days_ahead: Annotated[int, Field(ge=1, le=550, strict=True)] | None = None
    min_party: Annotated[int, Field(ge=1, le=500, strict=True)] | None = None
    max_party: Annotated[int, Field(ge=1, le=500, strict=True)] | None = None
    guest_selects_resource: bool | None = None
    requires_approval: bool | None = None
    cancel_free_hours: Annotated[int, Field(ge=0, le=720, strict=True)] | None = None
    policy_note: Annotated[str, StringConstraints(max_length=1000)] | None = None
    # Guests order from the table on their phone: not at all, once the waiter confirms, or directly.
    guest_orders: Literal["off", "approve", "direct"] | None = None
    hours: Annotated[list[HoursIn], Field(max_length=28)] | None = None


class HoursOut(BaseModel):
    weekday: int
    opens: str
    closes: str


class ResourceIn(StrictModel):
    kind: ResourceKind = "table"
    label: Annotated[str, StringConstraints(min_length=1, max_length=40)]
    zone: Annotated[str, StringConstraints(max_length=60)] | None = None
    min_capacity: Annotated[int, Field(ge=1, le=1000, strict=True)] | None = None
    max_capacity: Annotated[int, Field(ge=1, le=1000, strict=True)]
    features: Annotated[list[Tag], Field(max_length=20)] | None = None
    online: bool | None = None
    sort_order: Annotated[int, Field(ge=0, le=100000, strict=True)] | None = None


class ResourceOut(BaseModel):
    id: uuid.UUID
    kind: str
    label: str
    zone: str | None
    min_capacity: int
    max_capacity: int
    features: list[str]
    online: bool
    sort_order: int
    version: int


class OutletOut(BaseModel):
    id: uuid.UUID
    kind: str
    name: str
    description: str | None
    published: bool
    slot_minutes: int
    duration_minutes: int
    buffer_minutes: int
    lead_minutes: int
    max_days_ahead: int
    min_party: int
    max_party: int
    guest_selects_resource: bool
    requires_approval: bool
    cancel_free_hours: int
    policy_note: str | None
    guest_orders: str
    hours: list[HoursOut]
    version: int
    resources: list[ResourceOut] | None = None


class OutletList(BaseModel):
    data: list[OutletOut]


class BlockIn(StrictModel):
    date: date
    starts: time
    ends: time
    reason: Annotated[str, StringConstraints(min_length=2, max_length=200)]


class BlockOut(BaseModel):
    id: uuid.UUID
    resource_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    reason: str | None


class SlotResource(BaseModel):
    id: uuid.UUID
    label: str
    zone: str | None
    max_capacity: int
    features: list[str]


class Slot(BaseModel):
    time: str
    starts_at: datetime
    available: bool
    resources: list[SlotResource] | None = None


class AvailabilityOut(BaseModel):
    outlet_id: uuid.UUID
    date: date
    party_size: int
    timezone: str
    guest_selects_resource: bool
    slots: list[Slot]


class ReservationIn(StrictModel):
    outlet_id: uuid.UUID
    date: date
    time: time
    party_size: Annotated[int, Field(ge=1, le=1000, strict=True)]
    resource_ids: Annotated[list[uuid.UUID], Field(max_length=8)] | None = None
    duration_minutes: Annotated[int, Field(ge=15, le=1440, strict=True)] | None = None
    guest_name: Annotated[str, StringConstraints(min_length=2, max_length=120)]
    guest_email: EmailStr | None = None
    guest_phone: Phone | None = None
    occasion: Annotated[str, StringConstraints(max_length=60)] | None = None
    special_requests: Annotated[str, StringConstraints(max_length=1000)] | None = None
    preferences: Annotated[list[Tag], Field(max_length=10)] | None = None
    channel: Literal["direct", "phone", "walk_in"] | None = None
    stay_id: uuid.UUID | None = None


class ActionIn(StrictModel):
    reason: Annotated[str, StringConstraints(max_length=1000)] | None = None


class MoveIn(StrictModel):
    resource_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=8)]
    reason: Annotated[str, StringConstraints(max_length=1000)] | None = None


class OutletRef(BaseModel):
    id: uuid.UUID
    name: str
    kind: str


class HeldResource(BaseModel):
    id: uuid.UUID
    label: str
    zone: str | None


class TravellerTable(BaseModel):
    label: str
    zone: str | None


class EventOut(BaseModel):
    action: str
    actor_kind: str
    from_status: str | None
    to_status: str | None
    note: str | None
    at: datetime


class ReservationOut(BaseModel):
    id: uuid.UUID
    reference: str
    outlet: OutletRef
    channel: str
    status: Status
    starts_at: datetime
    ends_at: datetime
    local_date: date
    local_time: str
    timezone: str
    party_size: int
    guest_name: str
    guest_email: str | None
    guest_phone: str | None
    occasion: str | None
    special_requests: str | None
    preferences: list[str]
    resources: list[HeldResource]
    hold_expires_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    free_cancellation_until: datetime
    created_at: datetime
    version: int
    events: list[EventOut] | None = None


class ReservationList(BaseModel):
    data: list[ReservationOut]


class TravellerReservationIn(StrictModel):
    slug: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    outlet_id: uuid.UUID
    date: date
    time: time
    party_size: Annotated[int, Field(ge=1, le=500, strict=True)]
    resource_ids: Annotated[list[uuid.UUID], Field(max_length=1)] | None = None
    guest_name: Annotated[str, StringConstraints(min_length=2, max_length=120)] | None = None
    guest_phone: Phone | None = None
    occasion: Annotated[str, StringConstraints(max_length=60)] | None = None
    special_requests: Annotated[str, StringConstraints(max_length=1000)] | None = None
    preferences: Annotated[list[Tag], Field(max_length=10)] | None = None


class TravellerProperty(BaseModel):
    slug: str | None
    name: str | None


class TravellerReservation(BaseModel):
    reference: str
    property: TravellerProperty | None
    outlet: OutletRef
    status: Status
    starts_at: datetime
    ends_at: datetime
    local_date: date
    local_time: str
    timezone: str
    party_size: int
    occasion: str | None
    special_requests: str | None
    preferences: list[str]
    resources: list[TravellerTable]
    cancelled_at: datetime | None
    cancel_reason: str | None
    free_cancellation_until: datetime
    created_at: datetime
    table_token: str | None = None  # while seated: order at the table (D120)


class TravellerReservationList(BaseModel):
    data: list[TravellerReservation]
