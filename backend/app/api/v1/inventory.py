"""/availability, /rates/periods, /inventory/blocks and /pricing/quote (E2, D103)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import Principal, Uow, has_step_up, require_permission
from app.core.errors import AppError
from app.schemas.inventory import (
    BlockIn,
    BlockList,
    BlockOut,
    CalendarOut,
    PeriodIn,
    PeriodList,
    PeriodOut,
    QuoteIn,
    StayQuoteOut,
)
from app.services import inventory as svc

router = APIRouter(tags=["inventory"])

RoomsRead = Annotated[Principal, Depends(require_permission("rooms.read"))]
RoomsManage = Annotated[Principal, Depends(require_permission("rooms.manage"))]
From = Annotated[date, Query(alias="from")]
To = Annotated[date, Query(alias="to")]


@router.get("/availability", response_model=CalendarOut, response_model_by_alias=True)
async def availability(
    request: Request, uow: Uow, principal: RoomsRead, start: From, end: To
) -> dict[str, Any]:
    """Per room type and night: rooms, booked, out of order, free, closed, the night's rate and
    restrictions. At most 93 days."""
    return await svc.calendar(uow, principal.tenant(request), start, end)


@router.get("/rates/periods", response_model=PeriodList)
async def periods(request: Request, uow: Uow, principal: RoomsRead) -> dict[str, Any]:
    return {"data": await svc.list_periods(uow, principal.tenant(request))}


@router.post("/rates/periods", status_code=201, response_model=PeriodOut)
async def add_period(body: PeriodIn, request: Request, uow: Uow, principal: RoomsManage) -> dict[str, Any]:
    """A period that sets or adjusts a rate needs step-up, like any rate change."""
    ctx = principal.tenant(request)
    return await svc.put_period(uow, ctx, None, body.model_dump(), stepped_up=has_step_up(request, principal))


@router.put("/rates/periods/{period_id}", response_model=PeriodOut)
async def edit_period(
    period_id: uuid.UUID, body: PeriodIn, request: Request, uow: Uow, principal: RoomsManage
) -> dict[str, Any]:
    ctx = principal.tenant(request)
    return await svc.put_period(
        uow, ctx, period_id, body.model_dump(), stepped_up=has_step_up(request, principal)
    )


@router.delete("/rates/periods/{period_id}", status_code=204)
async def remove_period(period_id: uuid.UUID, request: Request, uow: Uow, principal: RoomsManage) -> Response:
    ctx = principal.tenant(request)
    await svc.delete_period(uow, ctx, period_id, stepped_up=has_step_up(request, principal))
    return Response(status_code=204)


@router.get("/inventory/blocks", response_model=BlockList)
async def blocks(request: Request, uow: Uow, principal: RoomsRead, start: From, end: To) -> dict[str, Any]:
    return {"data": await svc.list_blocks(uow, principal.tenant(request), start, end)}


@router.post("/inventory/blocks", status_code=201, response_model=BlockOut)
async def add_block(body: BlockIn, request: Request, uow: Uow, principal: RoomsManage) -> dict[str, Any]:
    """Close a room type (or the whole property) or take one room out of order for some nights."""
    return await svc.add_block(uow, principal.tenant(request), body.model_dump())


@router.delete("/inventory/blocks/{block_id}", status_code=204)
async def remove_block(block_id: uuid.UUID, request: Request, uow: Uow, principal: RoomsManage) -> Response:
    await svc.delete_block(uow, principal.tenant(request), block_id)
    return Response(status_code=204)


@router.post("/pricing/quote", response_model=StayQuoteOut)
async def quote(body: QuoteIn, request: Request, uow: Uow, principal: RoomsRead) -> dict[str, Any]:
    """What a stay would cost and whether it can be booked, from the server's own rules."""
    if body.departure <= body.arrival:
        raise AppError(
            "VALIDATION_FAILED",
            "Check-out must be after check-in.",
            details={"fields": [{"field": "departure", "problem": "After check-in.", "type": "value_error"}]},
        )
    q, tightest, rt = await svc.quote(
        uow.session,
        principal.tenant(request),
        body.room_type_id,
        body.arrival,
        body.departure,
        body.adults,
        body.children or 0,
    )
    return svc.quote_payload(q, tightest, rt)
