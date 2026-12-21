"""Bookings and cancellation policies (D104)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.common import Money, SignedMoney, StrictModel

Bp = Annotated[int, Field(ge=0, le=10000, strict=True)]
Phone = Annotated[str, StringConstraints(pattern=r"^\+[0-9]{6,15}$")]
ReasonCode = Literal["guest_request", "death_or_hospitalisation", "property_request", "other"]
BookingStatus = Literal["held", "confirmed", "cancelled", "no_show", "expired", "completed"]


class Tier(StrictModel):
    min_days: Annotated[int, Field(ge=0, le=365, strict=True)]
    fee_bp: Bp


class PolicyIn(StrictModel):
    name: Annotated[str, StringConstraints(min_length=2, max_length=80)]
    tiers: Annotated[list[Tier], Field(max_length=6)]
    late_fee_bp: Bp
    no_show_fee_bp: Bp
    non_refundable: bool | None = None
    is_default: bool | None = None


class PolicyOut(BaseModel):
    id: uuid.UUID
    name: str
    tiers: list[Tier]
    late_fee_bp: int
    no_show_fee_bp: int
    non_refundable: bool
    is_default: bool
    description: str
    version: int


class PolicyList(BaseModel):
    data: list[PolicyOut]


class BookingIn(StrictModel):
    room_type_id: uuid.UUID
    arrival: date
    departure: date
    adults: Annotated[int, Field(ge=1, le=20, strict=True)]
    children: Annotated[int, Field(ge=0, le=20, strict=True)] | None = None
    guest_name: Annotated[str, StringConstraints(min_length=2, max_length=120)]
    guest_email: EmailStr | None = None
    guest_phone: Phone | None = None
    special_requests: Annotated[str, StringConstraints(max_length=1000)] | None = None
    policy_id: uuid.UUID | None = None
    expected_total_minor: Annotated[int, Field(ge=0, strict=True)] | None = None
    channel: Literal["direct", "phone", "walk_in"] | None = None
    hold: bool | None = None


class CancelIn(StrictModel):
    reason_code: ReasonCode
    reason: Annotated[str, StringConstraints(max_length=1000)] | None = None


class ChangeDates(StrictModel):
    arrival: date
    departure: date


class ChangeDatesIn(ChangeDates):
    expected_total_minor: Annotated[int, Field(ge=0, strict=True)]


class ChangeQuote(BaseModel):
    arrival_date: date
    departure_date: date
    nights: int
    current_total: Money
    new_total: Money
    difference: SignedMoney  # negative when the new dates cost less


class BookingRoomType(BaseModel):
    id: uuid.UUID
    name: str


class BookingEventOut(BaseModel):
    action: str
    actor_kind: str
    from_status: str | None
    to_status: str | None
    note: str | None
    at: datetime


class BookingOut(BaseModel):
    id: uuid.UUID
    reference: str
    channel: str
    status: BookingStatus
    room_type: BookingRoomType
    room: str | None
    stay_id: uuid.UUID
    stay_status: str | None
    arrival_date: date
    departure_date: date
    nights: int
    adults: int
    children: int
    guest_name: str
    guest_email: str | None
    guest_phone: str | None
    special_requests: str | None
    payment_mode: str
    total: Money
    price: dict[str, Any]
    policy: dict[str, Any]
    hold_expires_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None
    cancel_reason_code: str | None
    cancellation_fee: Money | None
    created_at: datetime
    version: int
    paid: Money | None = None
    refunded: Money | None = None
    events: list[BookingEventOut] | None = None


class BookingList(BaseModel):
    data: list[BookingOut]
    next_cursor: str | None = None
