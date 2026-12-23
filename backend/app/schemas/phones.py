"""A guest's own phone on their stay (D118)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, StringConstraints

from app.schemas.common import Money, StrictModel
from app.schemas.gratuity import GratuityOut


class PhoneCode(BaseModel):
    code: str
    url: str
    qr_svg: str  # an image data URI
    expires_in: int


class PhoneOut(BaseModel):
    id: uuid.UUID
    name: str
    joined_at: datetime


class PhoneList(BaseModel):
    data: list[PhoneOut]


class JoinStay(StrictModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=12)]


class AskFor(StrictModel):
    wanted: bool = True  # false takes the request back


class MyStay(BaseModel):
    id: uuid.UUID
    hotel: str
    locale: str
    timezone: str
    state: Literal["upcoming", "in_house", "leaving"]
    room: str | None
    arrival_date: date
    departure_date: date
    checkout_time: str
    can_check_in: bool
    check_in_requested_at: datetime | None
    check_out_requested_at: datetime | None
    ordering_enabled: bool
    booked_by_me: bool
    tip_offer: Money | None
    tips: GratuityOut  # the rule for tipping on the whole stay


class MyStays(BaseModel):
    data: list[MyStay]
