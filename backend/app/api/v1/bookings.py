"""/bookings and /cancellation-policies: the booking engine for the property's staff (D104).
The marketplace (E3) books through the same service."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import IdemUser, Principal, Uow, require_permission, state_of
from app.schemas.bookings import (
    BookingIn,
    BookingList,
    BookingOut,
    BookingStatus,
    CancelIn,
    ChangeDates,
    ChangeDatesIn,
    ChangeQuote,
    PolicyIn,
    PolicyList,
    PolicyOut,
)
from app.services import bookings as svc

router = APIRouter(tags=["bookings"])

StaysRead = Annotated[Principal, Depends(require_permission("stays.read"))]
StaysManage = Annotated[Principal, Depends(require_permission("stays.manage"))]
RoomsManage = Annotated[Principal, Depends(require_permission("rooms.manage"))]


def pdf_response(reference: str, pdf: bytes) -> Response:
    return Response(
        pdf,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="diyneco-{reference}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


async def _done(idem: Any, uow: Uow, result: dict[str, Any], status: int = 200) -> Response:
    response: Response = await idem.complete(
        uow, status, BookingOut.model_validate(result).model_dump(mode="json")
    )
    return response


@router.get("/bookings", response_model=BookingList)
async def list_bookings(
    request: Request,
    uow: Uow,
    principal: StaysRead,
    status: Annotated[BookingStatus | None, Query()] = None,
    arriving_from: Annotated[date | None, Query()] = None,
    arriving_to: Annotated[date | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> dict[str, Any]:
    rows = await svc.list_bookings(
        uow,
        principal.tenant(request),
        status=status,
        arriving_from=arriving_from,
        arriving_to=arriving_to,
        limit=limit,
    )
    return {"data": rows}


@router.get("/bookings/{booking_id}", response_model=BookingOut)
async def get_booking(
    booking_id: uuid.UUID, request: Request, uow: Uow, principal: StaysRead
) -> dict[str, Any]:
    return await svc.get(uow, principal.tenant(request), booking_id)


@router.post("/bookings", status_code=201, response_model=BookingOut)
async def create_booking(
    idem: IdemUser, body: BookingIn, request: Request, uow: Uow, principal: StaysManage
) -> Response:
    """Prices on the server, locks the room type, assigns a free room and creates the stay.
    Send `expected_total_minor` to refuse a booking whose price changed since it was shown."""
    data = body.model_dump()
    result = await svc.create(
        state_of(request), uow, principal.tenant(request), data, channel=data.get("channel") or "direct"
    )
    return await _done(idem, uow, result, 201)


@router.post("/bookings/{booking_id}/confirm", response_model=BookingOut)
async def confirm_booking(
    idem: IdemUser, booking_id: uuid.UUID, request: Request, uow: Uow, principal: StaysManage
) -> Response:
    return await _done(
        idem, uow, await svc.confirm(state_of(request), uow, principal.tenant(request), booking_id)
    )


@router.post("/bookings/{booking_id}/cancel", response_model=BookingOut)
async def cancel_booking(
    idem: IdemUser, booking_id: uuid.UUID, body: CancelIn, request: Request, uow: Uow, principal: StaysManage
) -> Response:
    """The fee follows the policy frozen on the booking; death or hospitalisation is free."""
    result = await svc.cancel(uow, principal.tenant(request), booking_id, body.reason_code, body.reason)
    return await _done(idem, uow, result)


@router.post("/bookings/{booking_id}/no-show", response_model=BookingOut)
async def no_show(
    idem: IdemUser, booking_id: uuid.UUID, request: Request, uow: Uow, principal: StaysManage
) -> Response:
    return await _done(idem, uow, await svc.no_show(uow, principal.tenant(request), booking_id))


@router.post("/bookings/{booking_id}/change-quote", response_model=ChangeQuote)
async def change_quote(
    booking_id: uuid.UUID, body: ChangeDates, request: Request, uow: Uow, principal: StaysManage
) -> dict[str, Any]:
    """The price of the booking on other dates. Changes nothing."""
    return await svc.change_quote(uow, principal.tenant(request), booking_id, body.model_dump())


@router.post("/bookings/{booking_id}/change-dates", response_model=BookingOut)
async def change_dates(
    idem: IdemUser,
    booking_id: uuid.UUID,
    body: ChangeDatesIn,
    request: Request,
    uow: Uow,
    principal: StaysManage,
) -> Response:
    """Moves a confirmed booking at the price just shown; the old price stays on record (D112)."""
    result = await svc.change_dates(
        state_of(request), uow, principal.tenant(request), booking_id, body.model_dump()
    )
    return await _done(idem, uow, result)


@router.get("/bookings/{booking_id}/confirmation.pdf", response_class=Response)
async def confirmation_pdf(
    booking_id: uuid.UUID, request: Request, uow: Uow, principal: StaysRead
) -> Response:
    reference, pdf = await svc.confirmation_pdf(uow, principal.tenant(request), booking_id)
    return pdf_response(reference, pdf)


@router.get("/cancellation-policies", response_model=PolicyList)
async def policies(request: Request, uow: Uow, principal: StaysRead) -> dict[str, Any]:
    return {"data": await svc.list_policies(uow, principal.tenant(request))}


@router.post("/cancellation-policies", status_code=201, response_model=PolicyOut)
async def add_policy(body: PolicyIn, request: Request, uow: Uow, principal: RoomsManage) -> dict[str, Any]:
    return await svc.put_policy(uow, principal.tenant(request), None, body.model_dump())


@router.put("/cancellation-policies/{policy_id}", response_model=PolicyOut)
async def edit_policy(
    policy_id: uuid.UUID, body: PolicyIn, request: Request, uow: Uow, principal: RoomsManage
) -> dict[str, Any]:
    """Bookings already made keep the policy they were made under."""
    return await svc.put_policy(uow, principal.tenant(request), policy_id, body.model_dump())
