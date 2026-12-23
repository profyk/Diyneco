"""Reservations for tables, venues, spas and activities (R1, D115).

/outlets and /reservations: the property's staff (outlets.manage to set up; reservations.read
and reservations.manage at the desk). /marketplace/properties/{slug}/outlets: public discovery
and availability. /customer/reservations: a traveller's own reservations."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import IdemAnon, IdemUser, Principal, Uow, require_permission, state_of
from app.api.v1.marketplace import Me, Public
from app.core.errors import AppError
from app.schemas.reservations import (
    ActionIn,
    AvailabilityOut,
    BlockIn,
    BlockOut,
    MoveIn,
    OutletIn,
    OutletList,
    OutletOut,
    ReservationIn,
    ReservationList,
    ReservationOut,
    ResourceIn,
    ResourceOut,
    Status,
    TravellerReservation,
    TravellerReservationIn,
    TravellerReservationList,
)
from app.services import reservations as svc

router = APIRouter(tags=["reservations"])
public_router = APIRouter(prefix="/marketplace", tags=["marketplace"])
customer_router = APIRouter(prefix="/customer", tags=["customer"])

Read = Annotated[Principal, Depends(require_permission("reservations.read"))]
Manage = Annotated[Principal, Depends(require_permission("reservations.manage"))]
Setup = Annotated[Principal, Depends(require_permission("outlets.manage"))]
Party = Annotated[int, Query(ge=1, le=1000)]


async def _done(idem: Any, uow: Uow, result: dict[str, Any], status: int = 200) -> Response:
    response: Response = await idem.complete(
        uow, status, ReservationOut.model_validate(result).model_dump(mode="json")
    )
    return response


# --- Set-up ----------------------------------------------------------------------------------


@router.get("/outlets", response_model=OutletList)
async def outlets(request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return {"data": await svc.list_outlets(uow, principal.tenant(request))}


@router.post("/outlets", status_code=201, response_model=OutletOut)
async def add_outlet(body: OutletIn, request: Request, uow: Uow, principal: Setup) -> dict[str, Any]:
    return await svc.put_outlet(uow, principal.tenant(request), None, body.model_dump())


@router.get("/outlets/{outlet_id}", response_model=OutletOut)
async def outlet(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return await svc.get_outlet(uow, principal.tenant(request), outlet_id)


@router.put("/outlets/{outlet_id}", response_model=OutletOut)
async def edit_outlet(
    outlet_id: uuid.UUID, body: OutletIn, request: Request, uow: Uow, principal: Setup
) -> dict[str, Any]:
    return await svc.put_outlet(uow, principal.tenant(request), outlet_id, body.model_dump())


@router.delete("/outlets/{outlet_id}", status_code=204)
async def remove_outlet(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Setup) -> Response:
    await svc.delete_outlet(uow, principal.tenant(request), outlet_id)
    return Response(status_code=204)


@router.post("/outlets/{outlet_id}/resources", status_code=201, response_model=ResourceOut)
async def add_resource(
    outlet_id: uuid.UUID, body: ResourceIn, request: Request, uow: Uow, principal: Setup
) -> dict[str, Any]:
    return await svc.put_resource(uow, principal.tenant(request), outlet_id, None, body.model_dump())


@router.put("/outlets/{outlet_id}/resources/{resource_id}", response_model=ResourceOut)
async def edit_resource(
    outlet_id: uuid.UUID,
    resource_id: uuid.UUID,
    body: ResourceIn,
    request: Request,
    uow: Uow,
    principal: Setup,
) -> dict[str, Any]:
    return await svc.put_resource(uow, principal.tenant(request), outlet_id, resource_id, body.model_dump())


@router.delete("/outlets/{outlet_id}/resources/{resource_id}", status_code=204)
async def remove_resource(
    outlet_id: uuid.UUID, resource_id: uuid.UUID, request: Request, uow: Uow, principal: Setup
) -> Response:
    await svc.delete_resource(uow, principal.tenant(request), outlet_id, resource_id)
    return Response(status_code=204)


@router.post("/outlets/{outlet_id}/resources/{resource_id}/blocks", status_code=201, response_model=BlockOut)
async def block_resource(
    outlet_id: uuid.UUID, resource_id: uuid.UUID, body: BlockIn, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    """Takes a table out of service for a time; refused while a reservation holds it."""
    return await svc.block(uow, principal.tenant(request), outlet_id, resource_id, body.model_dump())


@router.delete("/resource-blocks/{block_id}", status_code=204)
async def unblock(block_id: uuid.UUID, request: Request, uow: Uow, principal: Manage) -> Response:
    await svc.unblock(uow, principal.tenant(request), block_id)
    return Response(status_code=204)


@router.get("/outlets/{outlet_id}/availability", response_model=AvailabilityOut)
async def staff_availability(
    outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Read, date: date, party: Party
) -> dict[str, Any]:
    return await svc.availability(uow, principal.tenant(request), outlet_id, date, party, public=False)


# --- The reservation book ----------------------------------------------------------------------


@router.get("/reservations", response_model=ReservationList)
async def book(
    request: Request,
    uow: Uow,
    principal: Read,
    outlet_id: uuid.UUID | None = None,
    date: date | None = None,
    status: Status | None = None,
) -> dict[str, Any]:
    rows = await svc.list_reservations(
        uow, principal.tenant(request), outlet_id=outlet_id, day=date, status=status
    )
    return {"data": rows}


@router.get("/reservations/{reservation_id}", response_model=ReservationOut)
async def reservation(
    reservation_id: uuid.UUID, request: Request, uow: Uow, principal: Read
) -> dict[str, Any]:
    return await svc.get(uow, principal.tenant(request), reservation_id)


@router.post("/reservations", status_code=201, response_model=ReservationOut)
async def reserve(
    idem: IdemUser, body: ReservationIn, request: Request, uow: Uow, principal: Manage
) -> Response:
    """Phone, desk and walk-in reservations. Without resource_ids the smallest free table that
    seats the party is taken; with several ids, tables are joined for a large party."""
    data = body.model_dump()
    result = await svc.create(
        state_of(request), uow, principal.tenant(request), data, channel=data.get("channel") or "phone"
    )
    return await _done(idem, uow, result, 201)


@router.post("/reservations/{reservation_id}/move", response_model=ReservationOut)
async def move(
    idem: IdemUser, reservation_id: uuid.UUID, body: MoveIn, request: Request, uow: Uow, principal: Manage
) -> Response:
    """Moves the party to other tables, or joins tables, for the rest of its time."""
    result = await svc.move(uow, principal.tenant(request), reservation_id, body.resource_ids, body.reason)
    return await _done(idem, uow, result)


@router.post("/reservations/{reservation_id}/{action}", response_model=ReservationOut)
async def act(
    idem: IdemUser,
    reservation_id: uuid.UUID,
    action: str,
    body: ActionIn,
    request: Request,
    uow: Uow,
    principal: Manage,
) -> Response:
    """confirm, decline, arrive, seat, complete, cancel or no-show."""
    key = action.replace("-", "_")
    if key not in svc.TRANSITIONS:
        raise AppError("NOT_FOUND")
    result = await svc.transition(
        state_of(request), uow, principal.tenant(request), reservation_id, key, reason=body.reason
    )
    return await _done(idem, uow, result)


# --- Travellers --------------------------------------------------------------------------------


@public_router.get("/properties/{slug}/outlets", response_model=OutletList, dependencies=Public)
async def property_outlets(slug: str, uow: Uow) -> dict[str, Any]:
    return {"data": await svc.public_outlets(uow, slug)}


@public_router.get(
    "/properties/{slug}/outlets/{outlet_id}/availability", response_model=AvailabilityOut, dependencies=Public
)
async def property_availability(
    slug: str, outlet_id: uuid.UUID, uow: Uow, response: Response, date: date, party: Party
) -> dict[str, Any]:
    """Live: never cached, and checked again when the traveller books."""
    response.headers["Cache-Control"] = "no-store"
    return await svc.public_availability(uow, slug, outlet_id, date, party)


@customer_router.get("/reservations", response_model=TravellerReservationList)
async def my_reservations(uow: Uow, me: Me) -> dict[str, Any]:
    return {"data": await svc.my_reservations(uow, me.id)}


@customer_router.post("/reservations", status_code=201, response_model=TravellerReservation)
async def reserve_table(
    idem: IdemAnon, body: TravellerReservationIn, request: Request, uow: Uow, me: Me
) -> Response:
    result = await svc.customer_create(state_of(request), uow, me.customer, body.model_dump())
    response: Response = await idem.complete(
        uow, 201, TravellerReservation.model_validate(result).model_dump(mode="json")
    )
    return response


@customer_router.post("/reservations/{reference}/cancel", response_model=TravellerReservation)
async def cancel_mine(reference: str, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    return await svc.cancel_mine(state_of(request), uow, me.id, reference)
