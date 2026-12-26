"""Guests paying online into the property's own provider account (D121).

There is no field for a card or bank login anywhere here, and there never may be: the guest
types those on the provider's page only."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import Money, StrictModel

PaymentStatus = Literal["pending", "succeeded", "failed", "cancelled", "expired"]
RefundState = Literal["requested", "declined", "queued", "sent", "succeeded", "failed"]
Key = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z_]{2,40}$")]
Secret = Annotated[str, StringConstraints(max_length=500)]


# --- Connecting -----------------------------------------------------------------------------


class ProviderOption(BaseModel):
    value: str
    label: str


class ProviderField(BaseModel):
    key: str
    label: str
    help: str
    secret: bool
    required: bool
    options: list[ProviderOption]


class ProviderMethod(BaseModel):
    key: str
    label: str
    help: str


class ProviderOut(BaseModel):
    name: str
    label: str
    description: str
    sandbox: bool
    available: bool
    note: str | None
    methods: list[ProviderMethod]
    fields: list[ProviderField]
    steps: list[str]


class ConnectionOut(BaseModel):
    id: uuid.UUID
    provider: str
    label: str
    test_mode: bool
    taking_payments: bool
    credentials: dict[str, bool | str | None]  # a secret is only ever true or false here
    methods: list[str]
    for_stays: bool
    for_restaurant: bool
    for_bookings: bool
    webhook_url: str | None
    checked_at: datetime | None
    last_problem: str | None
    connected_at: datetime


class OnlinePaymentSetup(BaseModel):
    return_url: str
    providers: list[ProviderOut]
    connection: ConnectionOut | None


class ConnectionUses(StrictModel):
    methods: Annotated[list[Key], Field(min_length=1, max_length=10)]
    for_stays: bool = True
    for_restaurant: bool = True
    for_bookings: bool = True


class ConnectionIn(ConnectionUses):
    provider: Key
    test_mode: bool = False
    credentials: Annotated[dict[Key, Secret | None], Field(default_factory=dict, max_length=20)]


# --- The guest ------------------------------------------------------------------------------


class PayOptions(BaseModel):
    available: bool
    provider: str | None
    methods: list[str]
    test_mode: bool
    due: Money
    wait: str | None


class BookingPayOptions(BaseModel):
    available: bool
    provider: str | None
    methods: list[str]
    test_mode: bool


class PayIn(StrictModel):
    amount: Money | None = None  # empty: everything still owed
    tip: Money | None = None


class GuestPaymentOut(BaseModel):
    id: uuid.UUID
    purpose: Literal["stay", "restaurant"]
    property: str
    reference: str
    status: PaymentStatus
    amount: Money
    tip: Money
    total: Money
    applied: Money
    refunded: Money
    test_mode: bool
    sandbox: bool
    provider: str
    checkout_url: str | None
    created_at: datetime
    settled_at: datetime | None


class SimulatedOutcome(StrictModel):
    outcome: Literal["succeeded", "failed"]


# --- Staff ----------------------------------------------------------------------------------


class OnlineRefundOut(BaseModel):
    id: uuid.UUID
    payment_id: uuid.UUID | None  # empty for a booking
    purpose: Literal["stay", "restaurant", "booking"]
    reference: str
    kind: Literal["not_needed", "booking", "staff"]
    amount: Money
    reason: str
    status: RefundState
    problem: str | None
    test_mode: bool
    requested_by: str | None
    asked_by_me: bool
    decided_by: str | None
    created_at: datetime
    settled_at: datetime | None


class OnlineRefundList(BaseModel):
    data: list[OnlineRefundOut]


class OnlinePaymentOut(BaseModel):
    id: uuid.UUID
    purpose: Literal["stay", "restaurant"]
    stay_id: uuid.UUID | None
    check_id: uuid.UUID | None
    reference: str
    guest: str
    provider: str
    provider_ref: str | None
    status: PaymentStatus
    amount: Money
    tip: Money
    applied: Money
    tip_applied: Money
    refundable: Money
    test_mode: bool
    created_at: datetime
    settled_at: datetime | None


class OnlinePaymentList(BaseModel):
    data: list[OnlinePaymentOut]
    next_cursor: str | None


class RefundIn(StrictModel):
    amount: Money | None = None  # empty: all that is left
    reason: Annotated[str, StringConstraints(min_length=3, max_length=300)]


class RefundDecision(StrictModel):
    approve: bool


class WebhookReceived(BaseModel):
    status: str


# --- The admin panel ------------------------------------------------------------------------


class AdminProvider(BaseModel):
    name: str
    label: str
    description: str
    sandbox: bool
    countries: list[str]
    currencies: list[str]
    enabled: bool
    note: str | None
    connections: int


class AdminConnection(BaseModel):
    property_id: uuid.UUID
    property: str
    country: str
    provider: str
    test_mode: bool
    connected_at: datetime
    checked_at: datetime | None
    last_problem: str | None
    paid_count: int
    paid: Money
    waiting: int
    refunds_failed: int


class AdminOnlinePayments(BaseModel):
    providers: list[AdminProvider]
    connections: list[AdminConnection]


class ProviderSwitch(StrictModel):
    enabled: bool
    note: Annotated[str, StringConstraints(max_length=300)] | None = None
