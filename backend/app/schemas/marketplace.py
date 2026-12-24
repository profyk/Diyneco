"""Travellers and the public marketplace (D106)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.common import Money, StrictModel

Phone = Annotated[str, StringConstraints(pattern=r"^\+[0-9]{6,15}$")]
Country = Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")]
Language = Literal["en", "pt", "fr"]
Code = Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]
Password = Annotated[str, StringConstraints(min_length=1, max_length=256)]


class CustomerRegister(StrictModel):
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    email: EmailStr
    password: Password
    phone: Phone | None = None
    country: Country | None = None
    marketing_opt_in: bool | None = None
    marketing_consent_text: Annotated[str, StringConstraints(max_length=500)] | None = None


class EmailOnly(StrictModel):
    email: Annotated[str, StringConstraints(min_length=3, max_length=320)]


class EmailCode(StrictModel):
    email: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    code: Code


class CustomerLogin(StrictModel):
    email: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    password: Password


class CustomerReset(StrictModel):
    email: Annotated[str, StringConstraints(min_length=3, max_length=320)]
    code: Code
    password: Password


class CustomerRefresh(StrictModel):
    refresh_token: Annotated[str, StringConstraints(min_length=10, max_length=200)] | None = None


class CustomerOut(BaseModel):
    id: uuid.UUID
    email: str
    name: str
    phone: str | None
    country: str | None
    email_verified: bool
    marketing_opt_in: bool
    notify_reminders: bool = True
    notify_review_requests: bool = True
    notify_push: bool = True
    language: str | None = None
    profile_complete: bool = True
    created_at: datetime


class ProfileIn(StrictModel):
    """The form a new traveller fills in once, whichever way they signed up."""

    name: Annotated[str, StringConstraints(min_length=1, max_length=120, strip_whitespace=True)]
    phone: Phone
    country: Country
    language: Language
    marketing_opt_in: bool = False
    marketing_consent_text: Annotated[str, StringConstraints(max_length=500)] | None = None


class SupabaseSignIn(StrictModel):
    access_token: Annotated[str, StringConstraints(min_length=20, max_length=8192)]
    # After choosing a new password: every other phone and browser is signed out.
    end_other_sessions: bool = False


class SupabaseOptions(BaseModel):
    url: str
    publishable_key: str
    google: bool
    apple: bool


class SignInOptions(BaseModel):
    """How travellers sign in here. `supabase` is null where the API's own sign-in is used."""

    supabase: SupabaseOptions | None


class CustomerPatch(StrictModel):
    notify_push: bool | None = None
    language: Language | None = None
    notify_reminders: bool | None = None
    notify_review_requests: bool | None = None
    name: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None
    phone: Phone | None = None
    country: Country | None = None
    marketing_opt_in: bool | None = None
    marketing_consent_text: Annotated[str, StringConstraints(max_length=500)] | None = None


class CustomerTokens(BaseModel):
    access_token: str
    token_type: str = "Bearer"
    expires_in: int
    refresh_token: str | None
    customer: CustomerOut


class Accepted(BaseModel):
    status: str = "accepted"


# --- Marketplace ---------------------------------------------------------------------------


class StayPrice(BaseModel):
    room_type_id: uuid.UUID
    room_type: str
    nights: int
    total: Money
    available: int


class PropertyCard(BaseModel):
    sponsored: bool = False  # a paid placement, always labelled (D110)
    rating: float | None = None
    review_count: int = 0
    id: uuid.UUID
    slug: str
    name: str
    property_type: str | None
    country: str
    country_name: str
    region: str | None
    city: str | None
    suburb: str | None
    headline: str | None
    latitude: float | None
    longitude: float | None
    amenities: list[str]
    from_price: Money | None
    image: str | None
    image_count: int
    verified: bool
    inspected: bool
    max_guests: int
    distance_km: float | None
    stay: StayPrice | None


class Facet(BaseModel):
    value: str
    count: int
    name: str | None = None


class Facets(BaseModel):
    property_types: list[Facet]
    countries: list[Facet]
    cities: list[Facet]


class SearchOut(BaseModel):
    data: list[PropertyCard]
    total: int
    page: int
    page_size: int
    facets: Facets
    sort: str


class Place(BaseModel):
    kind: str
    label: str
    country: str
    city: str | None = None
    region: str | None = None
    count: int | None = None


class PropertyHit(BaseModel):
    slug: str
    name: str
    city: str | None
    country: str


class SuggestOut(BaseModel):
    places: list[Place]
    properties: list[PropertyHit]


class Destination(BaseModel):
    country: str
    country_name: str
    region: str | None
    city: str | None
    count: int
    from_price: Money | None


class DestinationList(BaseModel):
    data: list[Destination]


class PropertyImageOut(BaseModel):
    url: str
    thumb: str
    caption: str | None
    area: str | None


class RoomTypeOffer(BaseModel):
    id: str
    name: str
    description: str | None
    capacity: int | None
    max_adults: int | None
    max_children: int | None
    beds: list[dict[str, Any]]
    size_m2: int | None
    amenities: list[str]
    from_price: Money
    images: list[str]
    quote: dict[str, Any] | None


class Supplier(BaseModel):
    legal_name: str
    registration_number: str | None
    phone: str | None
    email: str | None
    address: str


class PropertyPage(PropertyCard):
    description: str
    address_line: str | None
    check_in_from: time | None
    check_out_until: time | None
    house_rules: str | None
    children_allowed: bool
    pets_allowed: bool
    smoking_allowed: bool
    images: list[PropertyImageOut]
    room_types: list[RoomTypeOffer]
    policy: str
    supplier: Supplier
    verified_at: datetime


class MarketplaceBookingIn(StrictModel):
    slug: Annotated[str, StringConstraints(min_length=1, max_length=120)]
    room_type_id: uuid.UUID
    arrival: date
    departure: date
    adults: Annotated[int, Field(ge=1, le=20, strict=True)]
    children: Annotated[int, Field(ge=0, le=20, strict=True)] | None = None
    guest_name: Annotated[str, StringConstraints(min_length=2, max_length=120)] | None = None
    guest_phone: Phone | None = None
    special_requests: Annotated[str, StringConstraints(max_length=1000)] | None = None
    expected_total_minor: Annotated[int, Field(ge=0, strict=True)]
    accept_policy: bool
    payment: Literal["at_property", "online"] | None = None


class TravellerProperty(BaseModel):
    slug: str
    name: str
    city: str | None
    country: str


class TravellerBooking(BaseModel):
    reference: str
    status: str
    property: TravellerProperty | None
    room_type: str
    arrival_date: date
    departure_date: date
    nights: int
    adults: int
    children: int
    total: Money
    payment_mode: str
    policy: str | None
    cancellation_fee: Money | None
    cancelled_at: datetime | None
    created_at: datetime
    paid: Money | None = None
    refunded: Money | None = None
    checkout_url: str | None = None
    test_mode: bool | None = None
    payment_result: str | None = None


class SandboxOutcome(StrictModel):
    outcome: Literal["succeeded", "failed"]


class TravellerBookingList(BaseModel):
    data: list[TravellerBooking]


class FavouriteList(BaseModel):
    data: list[uuid.UUID]


class CardList(BaseModel):
    data: list[PropertyCard]
