"""Ordering from a restaurant table on the guest's phone (D120), the menu anyone may read, and
the QR codes a restaurant prints."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request, Response

from app.api.deps import IdemUser, Uow, state_of
from app.api.v1.marketplace import Me, Public
from app.api.v1.reservations import Setup
from app.schemas.orders import GuestMenu, Quote, QuoteRequest
from app.schemas.table_orders import TableCodeList, TableOrderIn, TableView, TipOffer
from app.services.restaurant import table_orders as svc

router = APIRouter(tags=["restaurant"])
public_router = APIRouter(prefix="/marketplace", tags=["marketplace"])
customer_router = APIRouter(prefix="/customer/tables", tags=["customer tables"])


@router.get("/outlets/{outlet_id}/table-codes", response_model=TableCodeList)
async def codes(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Setup) -> dict[str, Any]:
    return {"data": await svc.codes(state_of(request), uow, principal.tenant(request), outlet_id)}


@router.post("/outlets/{outlet_id}/table-codes/{resource_id}/replace", response_model=TableCodeList)
async def replace_code(
    outlet_id: uuid.UUID, resource_id: uuid.UUID, request: Request, uow: Uow, principal: Setup
) -> dict[str, Any]:
    ctx = principal.tenant(request)
    await svc.new_code(uow, ctx, outlet_id, resource_id)
    return {"data": await svc.codes(state_of(request), uow, ctx, outlet_id)}


@public_router.get("/properties/{slug}/menu", response_model=GuestMenu, dependencies=Public)
async def property_menu(slug: str, request: Request, uow: Uow) -> dict[str, Any]:
    """Dishes and drinks with photos, videos, ingredients and allergens, and the service added."""
    return await svc.public_menu(state_of(request), uow, slug)


@customer_router.get("/{token}", response_model=TableView)
async def table(token: str, uow: Uow, me: Me) -> dict[str, Any]:
    return await svc.view(uow, await svc.enter(uow, me.id, token), me.id)


@customer_router.get("/{token}/menu", response_model=GuestMenu)
async def menu(token: str, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    return await svc.menu(state_of(request), uow, await svc.enter(uow, me.id, token))


@customer_router.post("/{token}/quote", response_model=Quote)
async def quote(token: str, body: QuoteRequest, uow: Uow, me: Me) -> dict[str, Any]:
    return await svc.quote(uow, await svc.enter(uow, me.id, token), body.model_dump()["lines"])


@customer_router.post("/{token}/orders", status_code=201, response_model=TableView)
async def order(idem: IdemUser, token: str, body: TableOrderIn, uow: Uow, me: Me) -> Response:
    """Adds to the table's open bill, at the total the guest was shown."""
    result = await svc.order(uow, await svc.enter(uow, me.id, token), me.id, body.model_dump())
    return await idem.complete(uow, 201, TableView.model_validate(result).model_dump(mode="json"))


@customer_router.post("/{token}/ask-bill", response_model=TableView)
async def ask_bill(token: str, body: TipOffer, uow: Uow, me: Me) -> dict[str, Any]:
    return await svc.ask_for_bill(uow, await svc.enter(uow, me.id, token), me.id, body.model_dump()["tip"])
