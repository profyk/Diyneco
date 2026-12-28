"""Traveller notifications and the phones they go to (migration 0058, DECISIONS D123)."""

from __future__ import annotations

from sqlalchemy import text

from app.models.base import Base, Mapped, SmallInteger, datetime, mapped_column, uuid
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated


class CustomerPushDevice(Base):
    __tablename__ = "customer_push_devices"
    id: Mapped[uuid.UUID] = _pk()
    customer_id: Mapped[uuid.UUID]
    family_id: Mapped[uuid.UUID]
    platform: Mapped[str]
    token: Mapped[str]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    disabled_at: Mapped[datetime | None]


class CustomerNotification(Base):
    __tablename__ = "customer_notifications"
    id: Mapped[uuid.UUID] = _pk()
    customer_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    link: Mapped[str | None]
    dedupe_key: Mapped[str]
    created_at: Mapped[datetime] = _created()
    read_at: Mapped[datetime | None]


class CustomerPushDelivery(Base):
    __tablename__ = "customer_push_deliveries"
    id: Mapped[uuid.UUID] = _pk()
    notification_id: Mapped[uuid.UUID]
    device_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(server_default=text("'pending'"))
    attempts: Mapped[int] = mapped_column(SmallInteger, server_default=text("0"))
    next_try_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    ticket: Mapped[str | None]
    problem: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
