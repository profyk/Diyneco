"""Guests' phones linked to a stay (migration 0053, DECISIONS D118)."""

from __future__ import annotations

from sqlalchemy import text

from app.models.base import Base, LargeBinary, Mapped, datetime, mapped_column, uuid
from app.models.base import created_at as _created
from app.models.base import pk as _pk


class StayPhone(Base):
    __tablename__ = "stay_phones"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    stay_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID]
    joined_at: Mapped[datetime] = mapped_column(server_default=text("now()"))
    removed_at: Mapped[datetime | None]


class StayPhoneCode(Base):
    __tablename__ = "stay_phone_codes"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    stay_id: Mapped[uuid.UUID]
    code_hash: Mapped[bytes] = mapped_column(LargeBinary)
    expires_at: Mapped[datetime]
    used_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
