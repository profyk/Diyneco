"""Tip and service rules (migration 0054, DECISIONS D119)."""

from __future__ import annotations

from sqlalchemy import text

from app.models.base import ARRAY, UUID, Base, Integer, Mapped, datetime, mapped_column, uuid
from app.models.base import updated_at as _updated


class GratuityDefault(Base):
    __tablename__ = "gratuity_defaults"
    area: Mapped[str] = mapped_column(primary_key=True)
    mode: Mapped[str]
    percent_bp: Mapped[int] = mapped_column(server_default=text("0"))
    suggested_bp: Mapped[list[int]] = mapped_column(ARRAY(Integer), server_default=text("'{}'"))
    updated_by: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime] = _updated()


class GratuityRule(Base):
    __tablename__ = "gratuity_rules"
    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    area: Mapped[str] = mapped_column(primary_key=True)
    mode: Mapped[str]
    percent_bp: Mapped[int] = mapped_column(server_default=text("0"))
    suggested_bp: Mapped[list[int]] = mapped_column(ARRAY(Integer), server_default=text("'{}'"))
    updated_by: Mapped[uuid.UUID | None]
    updated_at: Mapped[datetime] = _updated()
