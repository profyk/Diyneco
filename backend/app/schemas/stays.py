"""Guests, billing profiles and stays."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints, model_validator

from app.schemas.common import Money, Name, SignedMoney, StrictModel

Phone = Annotated[str, StringConstraints(max_length=40, pattern=r"^[0-9+() -]{6,40}$")]
Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Reason = Annotated[str, StringConstraints(max_length=300)]
StayStatus = Literal["reserved", "checked_in", "active", "checkout_pending", "checked_out", "cancelled"]


# An ID or passport number: letters, digits, spaces and hyphens. Kept only if the hotel
# turns it on, encrypted with the hotel's data key, never returned (security spec, POPIA).
IdNumber = Annotated[
    str,
    StringConstraints(
        min_length=4, max_length=30, pattern=r"^[A-Za-z0-9][A-Za-z0-9 -]*$", strip_whitespace=True
    ),
]


class GuestCreate(StrictModel):
    name: Name
    email: EmailStr | None = None
    phone: Phone | None = None
    nationality: Country | None = None


class GuestRecordCreate(GuestCreate):
    """`POST /guests`: a guest record may also carry an ID number."""

    id_number: IdNumber | None = None


class GuestPatch(StrictModel):
    name: Name | None = None
    email: EmailStr | None = None
    phone: Phone | None = None
    nationality: Country | None = None
    id_number: IdNumber | None = None  # null removes it


class GuestOut(BaseModel):
    id: uuid.UUID
    name: str
    email: str | None
    phone: str | None
    nationality: str | None
    has_id_number: bool
    anonymised: bool
    created_at: datetime


class GuestList(BaseModel):
    data: list[GuestOut]
    next_cursor: str | None = None


class BillingProfileCreate(StrictModel):
    company_name: Name
    registration_number: Annotated[str, StringConstraints(max_length=40)] | None = None
    vat_number: Annotated[str, StringConstraints(min_length=2, max_length=30)] | None = None
    billing_address: dict[str, str] = Field(default_factory=dict, max_length=8)
    billing_email: EmailStr | None = None


class BillingProfileOut(BaseModel):
    id: uuid.UUID
    company_name: str
    registration_number: str | None
    vat_number: str | None
    billing_address: dict[str, str]
    billing_email: str | None


class BillingProfileList(BaseModel):
    data: list[BillingProfileOut]
    next_cursor: str | None = None


class Billing(StrictModel):
    type: Literal["personal", "company"] = "personal"
    billing_profile_id: uuid.UUID | None = None
    purchase_order: Annotated[str, StringConstraints(max_length=60)] | None = None
    traveller_name: Name | None = None

    @model_validator(mode="after")
    def _company(self) -> Billing:
        if self.type == "company" and self.billing_profile_id is None:
            raise ValueError("Company billing needs a billing_profile_id.")
        if self.type == "personal" and self.billing_profile_id is not None:
            raise ValueError("Personal billing takes no billing profile.")
        return self


class _GuestRef(StrictModel):
    guest_id: uuid.UUID | None = None
    guest: GuestCreate | None = None
    rate_override: Money | None = None
    rate_override_reason: Reason | None = None
    billing: Billing = Field(default_factory=Billing)
    training: bool = False

    @model_validator(mode="after")
    def _one_guest(self) -> _GuestRef:
        if (self.guest_id is None) == (self.guest is None):
            raise ValueError("Send either guest_id or guest.")
        return self


class StayCreate(_GuestRef):
    room_id: uuid.UUID
    arrival_date: date
    departure_date: date


class WalkIn(_GuestRef):
    nights: Annotated[int, Field(ge=1, le=90, strict=True)]


class RoomRef(BaseModel):
    id: uuid.UUID
    number: str


class GuestRef(BaseModel):
    id: uuid.UUID
    name: str


class FolioSummary(BaseModel):
    folio_id: uuid.UUID
    status: str
    accommodation: SignedMoney
    fnb: SignedMoney
    other: SignedMoney
    tips: SignedMoney
    paid: SignedMoney
    balance: SignedMoney


class StayOut(BaseModel):
    id: uuid.UUID
    status: StayStatus
    room: RoomRef
    guest: GuestRef
    arrival_date: date
    departure_date: date
    nights: int
    nightly_rate: Money
    billing_type: str
    billing_profile_id: uuid.UUID | None
    purchase_order: str | None
    traveller_name: str | None
    charges_blocked: bool
    is_training: bool
    checked_in_at: datetime | None
    checked_out_at: datetime | None
    check_in_requested_at: datetime | None  # asked for on the guest's phone (D118)
    check_out_requested_at: datetime | None
    tip_offer: Money | None  # offered on the guest's phone, taken with the payment (D119)
    folio: FolioSummary | None
    version: int


class StayList(BaseModel):
    data: list[StayOut]
    next_cursor: str | None = None


class StayDatesPatch(StrictModel):
    arrival_date: date | None = None
    departure_date: date | None = None


class StayMove(StrictModel):
    room_id: uuid.UUID
    reason: Reason | None = None


class AnonymiseRequest(StrictModel):
    reason: Annotated[str, StringConstraints(min_length=3, max_length=300)]


class AnonymiseOut(BaseModel):
    id: uuid.UUID
    anonymised: bool
