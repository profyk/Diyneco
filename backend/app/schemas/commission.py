"""Commission, promotions and dashboards (D110)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import Money, StrictModel


class StatementLine(BaseModel):
    reference: str
    kind: str
    date: date
    gross: Money
    base: Money
    rate_bp: int
    commission: Money
    proceeds: Money


class StatementTotal(BaseModel):
    currency: str
    stays: int
    gross: Money
    commission: Money
    proceeds: Money


class StatementOut(BaseModel):
    from_: date = Field(alias="from")
    to: date
    lines: list[StatementLine]
    totals: list[StatementTotal]
    model_config = {"populate_by_name": True}


class ChannelRow(BaseModel):
    channel: str
    bookings: int
    cancelled: int
    value: Money


class AccommodationKpis(BaseModel):
    from_: date = Field(alias="from")
    to: date
    currency: str
    rooms: int
    available_room_nights: int
    occupied_room_nights: int
    occupancy_pct: float
    revenue: Money
    adr: Money
    revpar: Money
    bookings: int
    cancellation_pct: float
    channels: list[ChannelRow]
    model_config = {"populate_by_name": True}


class RuleIn(StrictModel):
    scope: Literal["default", "country", "property_type", "property"]
    scope_key: Annotated[str, StringConstraints(max_length=60)] | None = None
    rate_bp: Annotated[int, Field(ge=0, le=5000, strict=True)]
    starts_on: date
    ends_on: date | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class RuleOut(BaseModel):
    id: uuid.UUID
    scope: str
    scope_key: str
    rate_bp: int
    starts_on: date
    ends_on: date | None
    note: str | None


class RuleList(BaseModel):
    data: list[RuleOut]


class PromotionIn(StrictModel):
    property_id: uuid.UUID
    starts_on: date
    ends_on: date
    price: Money
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class PromotionOut(BaseModel):
    id: uuid.UUID
    property_id: uuid.UUID
    property_name: str | None
    kind: str
    starts_on: date
    ends_on: date
    price: Money
    note: str | None
    cancelled: bool


class PromotionList(BaseModel):
    data: list[PromotionOut]


class CurrencyFacts(BaseModel):
    currency: str
    bookings: int
    cancelled: int
    no_shows: int
    gross_booking_value: Money
    commission_earned: Money
    stays_completed: int
    cash_held_by_diyneco: Money


class MarketplaceMetrics(BaseModel):
    from_: date = Field(alias="from")
    to: date
    live_properties: int
    customers: int
    by_currency: list[CurrencyFacts]
    model_config = {"populate_by_name": True}
