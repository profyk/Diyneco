"""Reviews, support tickets and feedback (D109)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import StrictModel

Score = Annotated[int, Field(ge=1, le=10, strict=True)]
Category = Literal[
    "complaint",
    "booking_dispute",
    "payment_dispute",
    "refund_request",
    "verification",
    "property_complaint",
    "general",
]
ReportReason = Literal["offensive", "false", "personal_data", "spam", "not_a_guest", "other"]


class ReviewIn(StrictModel):
    overall: Score
    cleanliness: Score | None = None
    location: Score | None = None
    staff: Score | None = None
    comfort: Score | None = None
    facilities: Score | None = None
    value: Score | None = None
    title: Annotated[str, StringConstraints(max_length=120)] | None = None
    body: Annotated[str, StringConstraints(max_length=4000)] | None = None


class ReviewOut(BaseModel):
    id: uuid.UUID
    reviewer_name: str
    stayed_on: str
    overall: int
    scores: dict[str, int]
    title: str | None
    body: str | None
    response: str | None
    response_at: datetime | None
    created_at: datetime
    status: str | None = None
    hidden_reason: str | None = None


class ReviewPage(BaseModel):
    rating: float | None
    count: int
    scores: dict[str, float]
    data: list[ReviewOut]
    page: int


class ReviewList(BaseModel):
    data: list[ReviewOut]


class ReportIn(StrictModel):
    reason: ReportReason
    note: Annotated[str, StringConstraints(max_length=1000)] | None = None


class ResponseIn(StrictModel):
    response: Annotated[str, StringConstraints(min_length=2, max_length=2000)]


class ModerationIn(StrictModel):
    action: Literal["hide", "restore"]
    reason: Annotated[str, StringConstraints(max_length=500)] | None = None


class OpenReport(BaseModel):
    report_id: uuid.UUID
    hotel_id: uuid.UUID
    review_id: uuid.UUID
    reason: str
    reporter_kind: str
    created_at: datetime
    review: ReviewOut


class OpenReportList(BaseModel):
    data: list[OpenReport]


class TicketIn(StrictModel):
    category: Category
    subject: Annotated[str, StringConstraints(min_length=3, max_length=160)]
    message: Annotated[str, StringConstraints(min_length=1, max_length=5000)]
    booking_reference: (
        Annotated[str, StringConstraints(pattern=r"^[Dd][Yy][0-9A-HJKMNP-TV-Za-hjkmnp-tv-z]{8}$")] | None
    ) = None


class MessageIn(StrictModel):
    message: Annotated[str, StringConstraints(min_length=1, max_length=5000)]
    internal: bool | None = None


class TicketMessage(BaseModel):
    author_kind: str
    author_name: str
    body: str
    internal: bool
    at: datetime


class TicketOut(BaseModel):
    id: uuid.UUID
    number: str
    requester_kind: str
    category: str
    subject: str
    booking_reference: str | None
    status: str
    priority: str
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None
    customer_id: uuid.UUID | None = None
    property_id: uuid.UUID | None = None
    assigned_to: uuid.UUID | None = None
    messages: list[TicketMessage] | None = None


class TicketList(BaseModel):
    data: list[TicketOut]


class TicketPatch(StrictModel):
    status: Literal["open", "waiting_on_requester", "waiting_on_property", "resolved", "closed"] | None = None
    priority: Literal["low", "normal", "high", "urgent"] | None = None
    assigned_to: uuid.UUID | None = None


class FeedbackIn(StrictModel):
    rating: Annotated[int, Field(ge=1, le=5, strict=True)]
    topic: (
        Literal["general", "search", "booking", "account", "property_app", "verification", "support"] | None
    ) = None
    comment: Annotated[str, StringConstraints(max_length=2000)] | None = None
    page: Annotated[str, StringConstraints(max_length=200)] | None = None


class FeedbackSource(BaseModel):
    source: str
    average: float
    count: int


class FeedbackItem(BaseModel):
    source: str
    rating: int
    topic: str
    comment: str | None
    page: str | None
    at: datetime


class FeedbackSummary(BaseModel):
    days: int
    by_source: list[FeedbackSource]
    latest: list[FeedbackItem]
