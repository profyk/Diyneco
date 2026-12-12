"""Availability, rate periods, inventory blocks, quotes and country charges (D103)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import Money, StrictModel

Nights = Annotated[int, Field(ge=1, le=365, strict=True)]


class CalendarNight(BaseModel):
    date: date
    rooms: int
    booked: int
    blocked: int
    available: int
    closed: bool
    rate: Money
    period: str | None
    min_stay: int | None
    closed_to_arrival: bool
    closed_to_departure: bool


class CalendarRoomType(BaseModel):
    id: uuid.UUID
    name: str
    listed: bool
    nights: list[CalendarNight]


class CalendarOut(BaseModel):
    from_: date = Field(alias="from")
    to: date
    currency: str
    room_types: list[CalendarRoomType]

    model_config = {"populate_by_name": True}


class PeriodIn(StrictModel):
    name: Annotated[str, StringConstraints(min_length=1, max_length=80)]
    room_type_id: uuid.UUID | None = None
    starts_on: date
    ends_on: date
    weekdays: Annotated[int, Field(ge=1, le=127, strict=True)] | None = None
    rate: Money | None = None
    adjust_bp: Annotated[int, Field(ge=-9000, le=50000, strict=True)] | None = None
    priority: Annotated[int, Field(ge=0, le=100, strict=True)] | None = None
    min_stay: Nights | None = None
    max_stay: Nights | None = None
    closed_to_arrival: bool | None = None
    closed_to_departure: bool | None = None


class PeriodOut(BaseModel):
    id: uuid.UUID
    room_type_id: uuid.UUID | None
    name: str
    starts_on: date
    ends_on: date
    weekdays: int
    rate: Money | None
    adjust_bp: int | None
    priority: int
    min_stay: int | None
    max_stay: int | None
    closed_to_arrival: bool
    closed_to_departure: bool
    version: int


class PeriodList(BaseModel):
    data: list[PeriodOut]
    next_cursor: str | None = None


class BlockIn(StrictModel):
    kind: Literal["closure", "maintenance"]
    room_type_id: uuid.UUID | None = None
    room_id: uuid.UUID | None = None
    starts_on: date
    ends_on: date
    reason: Annotated[str, StringConstraints(max_length=500)] | None = None


class BlockOut(BaseModel):
    id: uuid.UUID
    kind: str
    room_type_id: uuid.UUID | None
    room_id: uuid.UUID | None
    starts_on: date
    ends_on: date
    reason: str | None
    created_at: datetime


class BlockList(BaseModel):
    data: list[BlockOut]
    next_cursor: str | None = None


class QuoteIn(StrictModel):
    room_type_id: uuid.UUID
    arrival: date
    departure: date
    adults: Annotated[int, Field(ge=0, le=20, strict=True)]
    children: Annotated[int, Field(ge=0, le=20, strict=True)] | None = None


class QuoteProblem(BaseModel):
    code: str
    message: str


class QuoteNight(BaseModel):
    date: date
    rate: Money
    extra_guests: Money
    total: Money
    period: str | None


class QuoteCharge(BaseModel):
    code: str
    name: str
    amount: Money
    collected_for: str | None


class QuoteRoomType(BaseModel):
    id: uuid.UUID
    name: str


class StayQuoteOut(BaseModel):
    room_type: QuoteRoomType
    bookable: bool
    available: int
    problems: list[QuoteProblem]
    nights: list[QuoteNight]
    accommodation: Money
    charges: list[QuoteCharge]
    vat: Money
    total: Money
    engine: str


# --- Country charges (control plane) ---------------------------------------------------------


class ChargeIn(StrictModel):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_]{2,40}$")]
    name: Annotated[str, StringConstraints(min_length=2, max_length=80)]
    kind: Literal["percent", "per_night", "per_person_night", "per_stay"]
    rate_bp: Annotated[int, Field(ge=1, le=5000, strict=True)] | None = None
    amount: Money | None = None
    region_code: Annotated[str, StringConstraints(min_length=1, max_length=10)] | None = None
    vat_applies: bool | None = None
    collected_for: Annotated[str, StringConstraints(max_length=120)] | None = None
    starts_on: date
    ends_on: date | None = None


class ChargeOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    kind: str
    rate_bp: int | None
    amount: Money | None
    region_code: str | None
    vat_applies: bool
    collected_for: str | None
    starts_on: date
    ends_on: date | None
    draft: bool


class ChargeList(BaseModel):
    data: list[ChargeOut]
