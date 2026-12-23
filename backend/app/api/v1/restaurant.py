"""The restaurant floor (D116): floor plans by level, the live floor, walk-ins and the waitlist.
Drawing needs outlets.manage; the desk reads with reservations.read and seats with
reservations.manage. Guests see the published plan of a restaurant that lets them choose."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request, Response

from app.api.deps import IdemUser, Uow, state_of
from app.api.v1.marketplace import Public
from app.api.v1.reservations import Manage, Read, Setup, _done
from app.core.errors import AppError
from app.schemas.reservations import ReservationOut
from app.schemas.restaurant import (
    FloorOut,
    FloorPlanIn,
    FloorPlanList,
    FloorPlanOut,
    PublicFloorPlanList,
    WaitlistIn,
    WaitlistList,
    WaitlistOut,
    WalkInIn,
)
from app.services import reservations
from app.services.restaurant import floor_plans, live_floor, seating, waitlist

router = APIRouter(tags=["restaurant"])
public_router = APIRouter(prefix="/marketplace", tags=["marketplace"])


@router.get("/outlets/{outlet_id}/floor-plans", response_model=FloorPlanList)
async def plans(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return {"data": await floor_plans.list_plans(uow, principal.tenant(request), outlet_id)}


@router.post("/outlets/{outlet_id}/floor-plans", status_code=201, response_model=FloorPlanOut)
async def add_floor_plan(
    outlet_id: uuid.UUID, body: FloorPlanIn, request: Request, uow: Uow, principal: Setup
) -> dict[str, Any]:
    return await floor_plans.put_plan(uow, principal.tenant(request), outlet_id, None, body.model_dump())


@router.put("/outlets/{outlet_id}/floor-plans/{plan_id}", response_model=FloorPlanOut)
async def save_floor_plan(
    outlet_id: uuid.UUID, plan_id: uuid.UUID, body: FloorPlanIn, request: Request, uow: Uow, principal: Setup
) -> dict[str, Any]:
    """Saves a new version. base_version is the number it was opened at; 412 if it has moved on."""
    return await floor_plans.put_plan(uow, principal.tenant(request), outlet_id, plan_id, body.model_dump())


@router.delete("/outlets/{outlet_id}/floor-plans/{plan_id}", status_code=204)
async def remove_floor_plan(
    outlet_id: uuid.UUID, plan_id: uuid.UUID, request: Request, uow: Uow, principal: Setup
) -> Response:
    await floor_plans.delete_plan(uow, principal.tenant(request), outlet_id, plan_id)
    return Response(status_code=204)


@router.get("/outlets/{outlet_id}/floor", response_model=FloorOut)
async def floor_now(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    """Who is at each table now, who is next, and who is waiting."""
    return await live_floor.floor(uow, principal.tenant(request), outlet_id)


@router.post("/outlets/{outlet_id}/walk-ins", status_code=201, response_model=ReservationOut)
async def seat_walk_in(
    idem: IdemUser, outlet_id: uuid.UUID, body: WalkInIn, request: Request, uow: Uow, principal: Manage
) -> Response:
    """Seats a party now, at the chosen tables or the smallest free one that seats them."""
    result = await seating.walk_in(
        state_of(request), uow, principal.tenant(request), outlet_id, body.model_dump()
    )
    return await _done(idem, uow, result, 201)


@router.get("/outlets/{outlet_id}/waitlist", response_model=WaitlistList)
async def waiting(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    await reservations.get_outlet(uow, principal.tenant(request), outlet_id)
    return {"data": await waitlist.waiting(uow, principal.tenant(request), outlet_id)}


@router.post("/outlets/{outlet_id}/waitlist", status_code=201, response_model=WaitlistOut)
async def add_to_waitlist(
    outlet_id: uuid.UUID, body: WaitlistIn, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    return await waitlist.add_waiting(uow, principal.tenant(request), outlet_id, body.model_dump())


@router.post("/waitlist/{entry_id}/{action}", response_model=WaitlistOut)
async def act_on_waiting(
    entry_id: uuid.UUID, action: str, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    """notify, leave or cancel. Seating is POST /outlets/{outlet_id}/walk-ins."""
    if action not in waitlist.WAIT_ACTIONS:
        raise AppError("NOT_FOUND")
    return await waitlist.act_waiting(uow, principal.tenant(request), entry_id, action)


@public_router.get(
    "/properties/{slug}/outlets/{outlet_id}/floor-plans",
    response_model=PublicFloorPlanList,
    dependencies=Public,
)
async def property_floor_plans(slug: str, outlet_id: uuid.UUID, uow: Uow) -> dict[str, Any]:
    """The plan guests choose a table on; empty where the restaurant assigns tables."""
    return {"data": await floor_plans.public_plans(uow, slug, outlet_id)}
