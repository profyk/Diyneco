"""Reviews and support (migration 0045, DECISIONS D109)."""

from __future__ import annotations

from sqlalchemy import text

from app.models.base import Base, Mapped, SmallInteger, date, datetime, mapped_column, uuid
from app.models.base import created_at as _created
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated

SCORES = ("cleanliness", "location", "staff", "comfort", "facilities", "value")


class Review(Base):
    __tablename__ = "reviews"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    booking_id: Mapped[uuid.UUID]
    customer_id: Mapped[uuid.UUID]
    reviewer_name: Mapped[str]
    stayed_on: Mapped[date]
    overall: Mapped[int] = mapped_column(SmallInteger)
    cleanliness: Mapped[int | None] = mapped_column(SmallInteger)
    location: Mapped[int | None] = mapped_column(SmallInteger)
    staff: Mapped[int | None] = mapped_column(SmallInteger)
    comfort: Mapped[int | None] = mapped_column(SmallInteger)
    facilities: Mapped[int | None] = mapped_column(SmallInteger)
    value: Mapped[int | None] = mapped_column(SmallInteger)
    title: Mapped[str | None]
    body: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default=text("'published'"))
    hidden_reason: Mapped[str | None]
    response: Mapped[str | None]
    response_at: Mapped[datetime | None]
    response_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class ReviewReport(Base):
    __tablename__ = "review_reports"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    review_id: Mapped[uuid.UUID]
    reporter_kind: Mapped[str]
    reason: Mapped[str]
    note: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
    resolved_at: Mapped[datetime | None]
    resolved_by: Mapped[uuid.UUID | None]
    outcome: Mapped[str | None]


class SupportTicket(Base):
    __tablename__ = "support_tickets"
    id: Mapped[uuid.UUID] = _pk()
    number: Mapped[str] = mapped_column(
        server_default=text("('T-' || lpad(nextval('app.support_ticket_seq')::text, 6, '0'))")
    )
    requester_kind: Mapped[str]
    customer_id: Mapped[uuid.UUID | None]
    property_id: Mapped[uuid.UUID | None]
    requester_user: Mapped[uuid.UUID | None]
    category: Mapped[str]
    subject: Mapped[str]
    booking_reference: Mapped[str | None]
    status: Mapped[str] = mapped_column(server_default=text("'open'"))
    priority: Mapped[str] = mapped_column(server_default=text("'normal'"))
    assigned_to: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()
    resolved_at: Mapped[datetime | None]


class SupportMessage(Base):
    __tablename__ = "support_messages"
    id: Mapped[uuid.UUID] = _pk()
    ticket_id: Mapped[uuid.UUID]
    author_kind: Mapped[str]
    author_id: Mapped[uuid.UUID | None]
    author_name: Mapped[str]
    body: Mapped[str]
    internal: Mapped[bool] = mapped_column(server_default=text("false"))
    created_at: Mapped[datetime] = _created()


class PlatformFeedback(Base):
    __tablename__ = "platform_feedback"
    id: Mapped[uuid.UUID] = _pk()
    source: Mapped[str]
    customer_id: Mapped[uuid.UUID | None]
    property_id: Mapped[uuid.UUID | None]
    user_id: Mapped[uuid.UUID | None]
    rating: Mapped[int] = mapped_column(SmallInteger)
    topic: Mapped[str] = mapped_column(server_default=text("'general'"))
    comment: Mapped[str | None]
    page: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
