"""Guests paying online into the property's own account (migration 0055, DECISIONS D121)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.models.base import (
    ARRAY,
    CHAR,
    JSONB,
    Base,
    BigInteger,
    LargeBinary,
    Mapped,
    Text,
    datetime,
    mapped_column,
    uuid,
)
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated


class PaymentProviderSwitch(Base):
    __tablename__ = "payment_providers"
    name: Mapped[str] = mapped_column(primary_key=True)
    enabled: Mapped[bool] = mapped_column(server_default=text("true"))
    note: Mapped[str | None]
    updated_by: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime] = _updated()


class PaymentConnection(Base):
    __tablename__ = "payment_connections"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    provider: Mapped[str]
    test_mode: Mapped[bool]
    credentials_enc: Mapped[bytes | None] = mapped_column(LargeBinary)
    shown: Mapped[dict[str, Any]] = mapped_column(JSONB, server_default=text("'{}'"))
    methods: Mapped[list[str]] = mapped_column(ARRAY(Text))
    for_stays: Mapped[bool] = mapped_column(server_default=text("true"))
    for_restaurant: Mapped[bool] = mapped_column(server_default=text("true"))
    for_bookings: Mapped[bool] = mapped_column(server_default=text("true"))
    checked_at: Mapped[datetime | None]
    last_problem: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    disconnected_at: Mapped[datetime | None]


class GuestPayment(Base):
    __tablename__ = "guest_payments"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    connection_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID]
    purpose: Mapped[str]
    stay_id: Mapped[uuid.UUID | None]
    check_id: Mapped[uuid.UUID | None]
    reference: Mapped[str]
    provider: Mapped[str]
    provider_ref: Mapped[str | None]
    checkout_url: Mapped[str | None]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    tip_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    currency: Mapped[str] = mapped_column(CHAR(3))
    test_mode: Mapped[bool]
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    applied_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    tip_applied_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime]
    next_check_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    settled_at: Mapped[datetime | None]


class GuestRefund(Base):
    __tablename__ = "guest_refunds"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    connection_id: Mapped[uuid.UUID]
    guest_payment_id: Mapped[uuid.UUID | None]
    booking_attempt_id: Mapped[uuid.UUID | None]
    kind: Mapped[str]
    amount_minor: Mapped[int] = mapped_column(BigInteger)
    currency: Mapped[str] = mapped_column(CHAR(3))
    reason: Mapped[str]
    status: Mapped[str]
    round: Mapped[int] = mapped_column(server_default=text("1"))
    tries: Mapped[int] = mapped_column(server_default=text("0"))
    provider_ref: Mapped[str | None]
    problem: Mapped[str | None]
    next_try_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    requested_by: Mapped[uuid.UUID | None]
    decided_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    settled_at: Mapped[datetime | None]
