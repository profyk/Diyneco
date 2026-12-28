"""Traveller accounts (migration 0044, DECISIONS D106)."""

from __future__ import annotations

from sqlalchemy import text

from app.models.base import (
    CHAR,
    CITEXT,
    INET,
    Base,
    LargeBinary,
    Mapped,
    SmallInteger,
    datetime,
    mapped_column,
    uuid,
)
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated


class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[uuid.UUID] = _pk()
    email: Mapped[str] = mapped_column(CITEXT)
    name: Mapped[str]
    phone: Mapped[str | None]
    country: Mapped[str | None] = mapped_column(CHAR(2))
    password_hash: Mapped[str | None]
    email_verified_at: Mapped[datetime | None]
    failed_logins: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    locked_until: Mapped[datetime | None]
    marketing_opt_in: Mapped[bool] = mapped_column(server_default=text("false"))
    marketing_consent_text: Mapped[str | None]
    marketing_consent_at: Mapped[datetime | None]
    status: Mapped[str] = mapped_column(server_default=text("'active'"))
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    notify_reminders: Mapped[bool] = mapped_column(server_default=text("true"))  # D109
    notify_review_requests: Mapped[bool] = mapped_column(server_default=text("true"))
    auth_user_id: Mapped[uuid.UUID | None]  # the Supabase Auth user, D122
    language: Mapped[str | None]
    profile_completed_at: Mapped[datetime | None]
    notify_push: Mapped[bool] = mapped_column(server_default=text("true"))  # D123


class CustomerSession(Base):
    __tablename__ = "customer_sessions"
    id: Mapped[uuid.UUID] = _pk()
    customer_id: Mapped[uuid.UUID]
    family_id: Mapped[uuid.UUID]
    refresh_hash: Mapped[bytes] = mapped_column(LargeBinary)
    user_agent: Mapped[str | None]
    ip: Mapped[str | None] = mapped_column(INET)
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    expires_at: Mapped[datetime]
    revoked_at: Mapped[datetime | None]
    revoked_reason: Mapped[str | None]


class CustomerCode(Base):
    __tablename__ = "customer_codes"
    id: Mapped[uuid.UUID] = _pk()
    customer_id: Mapped[uuid.UUID]
    purpose: Mapped[str]
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()


class CustomerFavourite(Base):
    __tablename__ = "customer_favourites"
    customer_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    property_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = _created()
