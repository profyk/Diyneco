"""Signup, hotel profile, settings, roles and permissions."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.auth import Password
from app.schemas.common import Money, Name, StrictModel

Phone = Annotated[str, StringConstraints(max_length=40, pattern=r"^[0-9+() -]{6,40}$")]


class Address(StrictModel):
    line1: Annotated[str, StringConstraints(max_length=200)] | None = None
    line2: Annotated[str, StringConstraints(max_length=200)] | None = None
    city: Annotated[str, StringConstraints(max_length=100)] | None = None
    province: Annotated[str, StringConstraints(max_length=100)] | None = None
    # ISO 3166-2 code of the province or state (D85), e.g. "ZA-WC"; required at signup where
    # the country lists regions (GET /countries/{code}/regions), and it sets `province`.
    province_code: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}-[A-Z0-9]{1,3}$")] | None = None
    postal_code: Annotated[str, StringConstraints(max_length=20)] | None = None
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None


# International format (E.164): "+" and 7 to 15 digits, e.g. +27821234567 (D84).
MobilePhone = Annotated[str, StringConstraints(pattern=r"^\+[0-9]{6,15}$")]
PropertyType = Literal[
    "hotel",
    "boutique_hotel",
    "resort",
    "motel",
    "inn",
    "lodge",
    "safari_lodge",  # D105
    "tented_camp",
    "guest_house",
    "bed_and_breakfast",
    "farm_stay",
    "aparthotel",
    "serviced_apartments",
    "self_catering",
    "holiday_home",
    "country_house",
    "hostel",
    "camp",  # campsites, glamping and tented camps
    "other",
]
Website = Annotated[str, StringConstraints(max_length=200, pattern=r"^https?://[^\s]+$")]


class SignupOwner(StrictModel):
    name: Name
    email: EmailStr
    password: Password
    phone: MobilePhone | None = None  # the owner's mobile, for account and billing contact


class CountryOut(BaseModel):
    code: str
    name: str
    currency: str
    timezone: str
    timezones: list[str]  # every zone in the country, the main one first (D84)
    locale: str
    dial: str
    region: str
    tax_label: str
    tax_id_label: str
    tax_id_pattern: str | None
    tax_rate_bp: int | None  # a suggestion; the hotel confirms its own rate


class CountryList(BaseModel):
    data: list[CountryOut]


class RegionOut(BaseModel):
    code: str  # ISO 3166-2, e.g. ZA-WC
    name: str


class RegionList(BaseModel):
    label: str  # what the country calls them: Province, State, County...
    data: list[RegionOut]  # empty: the country lists none; the region is free text


class CurrencyOut(BaseModel):
    code: str
    name: str
    symbol: str
    decimals: int  # 0 (yen), 2 (most) or 3 (dinars): amounts are integers of 10^-decimals


class CurrencyList(BaseModel):
    data: list[CurrencyOut]


TaxId = Annotated[str, StringConstraints(min_length=2, max_length=30, strip_whitespace=True)]
Locale = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Z]{2})?$")]


class SignupHotel(StrictModel):
    name: Name
    # Where the hotel is (ISO 3166-1); it sets the data region and suggests the rest (D69).
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
    # Operating currency (ISO 4217). Left out, it is the country's currency (user decision, D69);
    # the sign-up form no longer asks (D84): it changes in settings until the first check-in.
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    # One of the country's zones (GET /countries); default: its main zone.
    timezone: Annotated[str, StringConstraints(max_length=64)] | None = None
    locale: Locale | None = None  # default: the country's
    legal_name: Name | None = None
    phone: Phone | None = None
    email: EmailStr | None = None
    address: Address | None = None
    property_type: PropertyType | None = None  # D84
    room_count: Annotated[int, Field(ge=1, le=5000)] | None = None
    website: Website | None = None


class SignupRequest(StrictModel):
    owner: SignupOwner
    hotel: SignupHotel
    # Ids of the current terms, privacy notice and data processing agreement for the hotel's
    # country (GET /legal/documents?country=..&audience=merchant), required once published (D70).
    accepted_documents: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class SignupResponse(BaseModel):
    status: str
    message: str


class PlanOut(BaseModel):
    # Empty during a trial without a plan (D76).
    code: str | None
    name: str | None
    subscription_status: str


class HotelOut(BaseModel):
    id: uuid.UUID
    name: str
    legal_name: str | None
    slug: str
    code: str  # Hotel ID (D82): staff enter it on tablets and in room service
    status: str
    address: dict[str, object]
    phone: str | None
    email: str | None
    logo_url: str | None
    country: str
    data_region: str
    property_type: str | None
    room_count: int | None
    website: str | None
    plan: PlanOut | None
    created_at: datetime
    version: int


class HotelPatch(StrictModel):
    name: Name | None = None
    legal_name: Name | None = None
    phone: Phone | None = None
    email: EmailStr | None = None
    address: Address | None = None
    property_type: PropertyType | None = None
    room_count: Annotated[int, Field(ge=1, le=5000)] | None = None
    website: Website | None = None


class InfoPage(StrictModel):
    """A page of hotel information on the guest tablet, such as breakfast times or the spa."""

    title: Annotated[str, StringConstraints(min_length=1, max_length=80, strip_whitespace=True)]
    body: Annotated[str, StringConstraints(min_length=1, max_length=4000, strip_whitespace=True)]


class SettingsOut(BaseModel):
    timezone: str
    currency: str
    vat_registered: bool
    vat_number: str | None
    vat_rate_bp: int
    accommodation_rates_include_vat: bool
    menu_prices_include_vat: bool
    room_charging_enabled: bool
    guest_phones_enabled: bool
    room_charge_auto_approve_limit: Money
    room_service_fee: Money
    checkout_override_allowed: bool
    room_status_after_checkout: Literal["cleaning", "available"]
    checkout_time: str
    wifi_name: str | None
    info_pages: list[InfoPage]
    invoice_prefix: str
    abridged_invoice_max: Money
    guest_data_retention_days: int
    guest_id_number_enabled: bool
    locale: str
    tax_label: str


class SettingsPatch(StrictModel):
    timezone: Annotated[str, StringConstraints(max_length=64)] | None = None
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    vat_registered: bool | None = None
    vat_number: TaxId | None = None  # checked against the hotel's country (D69)
    vat_rate_bp: Annotated[int, Field(ge=0, le=10000)] | None = None
    accommodation_rates_include_vat: bool | None = None
    menu_prices_include_vat: bool | None = None
    room_charging_enabled: bool | None = None
    guest_phones_enabled: bool | None = None  # guests may use their own phone (D118)
    room_charge_auto_approve_limit: Money | None = None
    room_service_fee: Money | None = None
    checkout_override_allowed: bool | None = None
    room_status_after_checkout: Literal["cleaning", "available"] | None = None
    checkout_time: Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")] | None = None
    wifi_name: Annotated[str, StringConstraints(max_length=64)] | None = None
    info_pages: Annotated[list[InfoPage], Field(max_length=20)] | None = None
    invoice_prefix: Annotated[str, StringConstraints(pattern=r"^[A-Z0-9]{2,8}$")] | None = None
    abridged_invoice_max: Money | None = None
    guest_data_retention_days: Annotated[int, Field(ge=365, le=3650)] | None = None
    guest_id_number_enabled: bool | None = None
    locale: Locale | None = None
    tax_label: Annotated[str, StringConstraints(min_length=1, max_length=30)] | None = None


class PermissionOut(BaseModel):
    code: str
    description: str
    sensitive: bool


class PermissionList(BaseModel):
    data: list[PermissionOut]
    next_cursor: str | None = None


class RoleOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    is_system: bool
    permissions: list[str]


class RoleList(BaseModel):
    data: list[RoleOut]
    next_cursor: str | None = None


class LogoUploadRequest(StrictModel):
    content_type: Literal["image/png", "image/jpeg", "image/svg+xml"]
    size_bytes: Annotated[int, Field(ge=1, le=2 * 1024 * 1024, strict=True)]


class LogoUploadOut(BaseModel):
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_at: datetime
    max_bytes: int


class OnboardingStep(BaseModel):
    key: str
    title: str
    done: bool


class OnboardingOut(BaseModel):
    steps: list[OnboardingStep]
    next_step: str | None
    completed: int
    total: int
