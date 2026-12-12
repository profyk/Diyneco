"""Marketplace listings and property verification (migration 0039, DECISIONS D99)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Double, text

from app.models.base import (
    ARRAY,
    CHAR,
    JSONB,
    Base,
    BigInteger,
    Integer,
    Mapped,
    SmallInteger,
    Text,
    date,
    datetime,
    mapped_column,
    text_array,
    time,
    uuid,
)
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated
from app.models.base import version as _version


class BusinessProfile(Base):
    __tablename__ = "business_profiles"
    hotel_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    registered_name: Mapped[str | None]
    trading_name: Mapped[str | None]
    registration_number: Mapped[str | None]
    business_type: Mapped[str | None]
    tax_number: Mapped[str | None]
    business_email: Mapped[str | None]
    business_phone: Mapped[str | None]
    rep_name: Mapped[str | None]
    rep_position: Mapped[str | None]
    rep_email: Mapped[str | None]
    rep_phone: Mapped[str | None]
    rep_id_number_enc: Mapped[bytes | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class VerificationRequirement(Base):
    __tablename__ = "verification_requirements"
    id: Mapped[uuid.UUID] = _pk()
    country: Mapped[str] = mapped_column(CHAR(2))
    property_type: Mapped[str | None]
    kind: Mapped[str]
    required: Mapped[bool]
    label: Mapped[str]
    help: Mapped[str | None]
    sort: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    draft: Mapped[bool] = mapped_column(server_default=text("true"))
    created_at: Mapped[datetime] = _created()


class PropertyDocument(Base):
    __tablename__ = "property_documents"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    path: Mapped[str]
    file_name: Mapped[str]
    content_type: Mapped[str]
    size_bytes: Mapped[int | None] = mapped_column(Integer)
    sha256: Mapped[str | None]
    state: Mapped[str] = mapped_column(server_default=text("'awaiting_upload'"))
    refused_reason: Mapped[str | None]
    scan_status: Mapped[str] = mapped_column(server_default=text("'not_scanned'"))
    review_status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    review_note: Mapped[str | None]
    reviewed_by: Mapped[uuid.UUID | None]
    reviewed_at: Mapped[datetime | None]
    expires_on: Mapped[date | None]
    replaced_by: Mapped[uuid.UUID | None]
    uploaded_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class VerificationCase(Base):
    __tablename__ = "verification_cases"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(server_default=text("'draft'"))
    submitted_at: Mapped[datetime | None]
    decided_at: Mapped[datetime | None]
    decided_by: Mapped[uuid.UUID | None]
    decision_reason: Mapped[str | None]
    info_requested: Mapped[str | None]
    assigned_to: Mapped[uuid.UUID | None]
    reverify_on: Mapped[date | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class VerificationCheck(Base):
    __tablename__ = "verification_checks"
    case_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(primary_key=True)
    hotel_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    note: Mapped[str | None]
    checked_by: Mapped[uuid.UUID | None]
    checked_at: Mapped[datetime | None]


class VerificationEvent(Base):
    __tablename__ = "verification_events"
    id: Mapped[uuid.UUID] = _pk()
    case_id: Mapped[uuid.UUID]
    hotel_id: Mapped[uuid.UUID]
    actor_id: Mapped[uuid.UUID | None]
    actor_kind: Mapped[str]
    action: Mapped[str]
    from_status: Mapped[str | None]
    to_status: Mapped[str | None]
    note: Mapped[str | None]
    created_at: Mapped[datetime] = _created()


class ListingProfile(Base):
    __tablename__ = "listing_profiles"
    hotel_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    headline: Mapped[str | None]
    description: Mapped[str | None]
    amenities: Mapped[list[str]] = text_array()
    languages: Mapped[list[str]] = text_array()
    check_in_from: Mapped[time | None]
    check_in_until: Mapped[time | None]
    check_out_until: Mapped[time | None]
    house_rules: Mapped[str | None]
    children_allowed: Mapped[bool] = mapped_column(server_default=text("true"))
    pets_allowed: Mapped[bool] = mapped_column(server_default=text("false"))
    smoking_allowed: Mapped[bool] = mapped_column(server_default=text("false"))
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    published: Mapped[bool] = mapped_column(server_default=text("false"))
    published_at: Mapped[datetime | None]
    moderation_status: Mapped[str] = mapped_column(server_default=text("'clear'"))
    moderation_reason: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class PropertyImage(Base):
    __tablename__ = "property_images"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    room_type_id: Mapped[uuid.UUID | None]
    path: Mapped[str]
    variants: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    caption: Mapped[str | None]
    area: Mapped[str] = mapped_column(server_default=text("'property'"))
    sort: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    created_by: Mapped[uuid.UUID]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class ListingProperty(Base):
    """The public projection the marketplace reads (no tenant: published facts only)."""

    __tablename__ = "listing_properties"
    property_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    slug: Mapped[str]
    name: Mapped[str]
    legal_name: Mapped[str | None]
    registration_number: Mapped[str | None]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    property_type: Mapped[str | None]
    country: Mapped[str] = mapped_column(CHAR(2))
    region: Mapped[str | None]
    city: Mapped[str | None]
    suburb: Mapped[str | None]
    address_line: Mapped[str | None]
    latitude: Mapped[float | None] = mapped_column(Double)
    longitude: Mapped[float | None] = mapped_column(Double)
    headline: Mapped[str | None]
    description: Mapped[str]
    amenities: Mapped[list[str]] = mapped_column(ARRAY(Text), server_default=text("'{}'"))
    currency: Mapped[str] = mapped_column(CHAR(3))
    from_price_minor: Mapped[int | None] = mapped_column(BigInteger)
    check_in_from: Mapped[time | None]
    check_out_until: Mapped[time | None]
    house_rules: Mapped[str | None]
    children_allowed: Mapped[bool]
    pets_allowed: Mapped[bool]
    smoking_allowed: Mapped[bool]
    images: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'"))
    room_types: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'"))
    verified_at: Mapped[datetime]
    inspected: Mapped[bool] = mapped_column(server_default=text("false"))
    rating_x10: Mapped[int | None] = mapped_column(SmallInteger)  # D109
    review_count: Mapped[int] = mapped_column(Integer, server_default=text("0"))
    search_text: Mapped[str]
    updated_at: Mapped[datetime] = _updated()


class Market(Base):
    """A country's marketplace gate (D102): closed, listing or live."""

    __tablename__ = "markets"
    country: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    marketplace_status: Mapped[str] = mapped_column(server_default=text("'closed'"))
    status_changed_at: Mapped[datetime] = _created()
    status_changed_by: Mapped[uuid.UUID | None]
    notes: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    version: Mapped[int] = _version()


class MarketCheck(Base):
    __tablename__ = "market_checks"
    country: Mapped[str] = mapped_column(CHAR(2), primary_key=True)
    item: Mapped[str] = mapped_column(primary_key=True)
    done: Mapped[bool] = mapped_column(server_default=text("false"))
    note: Mapped[str | None]
    checked_by: Mapped[uuid.UUID | None]
    checked_at: Mapped[datetime | None]
