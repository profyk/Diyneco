"""Reviews, support and feedback for hotels (/reviews, /support, /feedback) and Diyneco staff
(/admin/reviews, /admin/support, /admin/feedback) (D109)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import Principal, StepUp, Uow, require_permission, state_of
from app.schemas.care import (
    FeedbackIn,
    FeedbackSummary,
    MessageIn,
    ModerationIn,
    OpenReportList,
    ReportIn,
    ResponseIn,
    ReviewList,
    ReviewOut,
    TicketIn,
    TicketList,
    TicketOut,
    TicketPatch,
)
from app.services import reviews, support

router = APIRouter(tags=["care"])
admin_router = APIRouter(prefix="/admin", tags=["admin-care"])

HotelRead = Annotated[Principal, Depends(require_permission("hotel.read"))]
ListingManage = Annotated[Principal, Depends(require_permission("listing.manage"))]
Moderate = Annotated[Principal, Depends(require_permission("platform.listings.moderate"))]
Support = Annotated[Principal, Depends(require_permission("platform.support"))]
Metrics = Annotated[Principal, Depends(require_permission("platform.metrics"))]


@router.get("/reviews", response_model=ReviewList)
async def hotel_reviews(request: Request, uow: Uow, principal: HotelRead) -> dict[str, Any]:
    return {"data": await reviews.list_for_hotel(uow, principal.tenant(request))}


@router.post("/reviews/{review_id}/response", response_model=ReviewOut)
async def respond(
    review_id: uuid.UUID, body: ResponseIn, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    """The property's public answer, shown under the review."""
    return await reviews.respond(uow, principal.tenant(request), review_id, body.response)


@router.post("/reviews/{review_id}/report", status_code=204)
async def report(
    review_id: uuid.UUID, body: ReportIn, request: Request, uow: Uow, principal: ListingManage
) -> Response:
    """Properties can report a review to Diyneco; they can never hide one."""
    await reviews.report_by_hotel(uow, principal.tenant(request), review_id, body.reason, body.note)
    return Response(status_code=204)


@router.get("/support/tickets", response_model=TicketList)
async def my_tickets(request: Request, uow: Uow, principal: HotelRead) -> dict[str, Any]:
    return {"data": await support.mine(uow, property_id=principal.tenant(request).hotel_id)}


@router.post("/support/tickets", status_code=201, response_model=TicketOut)
async def open_ticket(body: TicketIn, request: Request, uow: Uow, principal: HotelRead) -> dict[str, Any]:
    ctx = principal.tenant(request)
    return await support.open_ticket(
        state_of(request),
        uow,
        body.model_dump(),
        kind="property",
        author_name=principal.name,
        property_id=ctx.hotel_id,
        user_id=principal.user_id,
    )


@router.get("/support/tickets/{ticket_id}", response_model=TicketOut)
async def read_ticket(
    ticket_id: uuid.UUID, request: Request, uow: Uow, principal: HotelRead
) -> dict[str, Any]:
    return await support.read(uow, ticket_id, property_id=principal.tenant(request).hotel_id)


@router.post("/support/tickets/{ticket_id}/messages", response_model=TicketOut)
async def reply_ticket(
    ticket_id: uuid.UUID, body: MessageIn, request: Request, uow: Uow, principal: HotelRead
) -> dict[str, Any]:
    ctx = principal.tenant(request)
    return await support.reply(
        uow,
        ticket_id,
        body.message,
        kind="property",
        author_name=principal.name,
        author_id=principal.user_id,
        property_id=ctx.hotel_id,
    )


@router.post("/feedback", status_code=204)
async def hotel_feedback(body: FeedbackIn, request: Request, uow: Uow, principal: HotelRead) -> Response:
    """How hotel staff rate Diyneco (1 to 5 stars and a comment)."""
    ctx = principal.tenant(request)
    await support.give_feedback(
        uow, body.model_dump(), source="property", property_id=ctx.hotel_id, user_id=principal.user_id
    )
    return Response(status_code=204)


# --- Diyneco staff -------------------------------------------------------------------------


@admin_router.get("/reviews/reports", response_model=OpenReportList)
async def open_reports(uow: Uow, principal: Moderate) -> dict[str, Any]:
    return {"data": await reviews.open_reports(uow)}


@admin_router.post("/reviews/{hotel_id}/{review_id}/moderation", response_model=ReviewOut)
async def moderate(
    hotel_id: uuid.UUID,
    review_id: uuid.UUID,
    body: ModerationIn,
    request: Request,
    uow: Uow,
    principal: Moderate,
    _s: StepUp,
) -> dict[str, Any]:
    return await reviews.moderate(
        uow, principal.for_hotel(request, hotel_id), review_id, body.action, body.reason
    )


@admin_router.get("/support", response_model=TicketList)
async def support_queue(
    uow: Uow, principal: Support, status: Annotated[str | None, Query(max_length=30)] = None
) -> dict[str, Any]:
    return {"data": await support.queue(uow, status)}


@admin_router.get("/support/{ticket_id}", response_model=TicketOut)
async def support_ticket(ticket_id: uuid.UUID, uow: Uow, principal: Support) -> dict[str, Any]:
    return await support.staff_read(uow, ticket_id)


@admin_router.post("/support/{ticket_id}/messages", response_model=TicketOut)
async def support_reply(
    ticket_id: uuid.UUID, body: MessageIn, request: Request, uow: Uow, principal: Support
) -> dict[str, Any]:
    return await support.staff_reply(
        state_of(request),
        uow,
        ticket_id,
        principal.platform_actor(request),
        body.message,
        bool(body.internal),
    )


@admin_router.patch("/support/{ticket_id}", response_model=TicketOut)
async def support_update(
    ticket_id: uuid.UUID, body: TicketPatch, uow: Uow, principal: Support
) -> dict[str, Any]:
    return await support.staff_update(uow, ticket_id, body.model_dump(exclude_unset=True))


@admin_router.get("/feedback", response_model=FeedbackSummary)
async def feedback(
    uow: Uow, principal: Metrics, days: Annotated[int, Query(ge=1, le=365)] = 30
) -> dict[str, Any]:
    return await support.feedback_summary(uow, days)
