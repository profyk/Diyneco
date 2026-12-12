"""/admin/countries: the countries where new hotels can sign up (operational countries, D84).
Switching a country needs step-up and a reason, and is audited."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import Principal, StepUp, Uow, require_permission
from app.schemas.countries import AdminCountryList, AdminCountryOut, CountryCode, CountryPut
from app.schemas.inventory import ChargeIn, ChargeList, ChargeOut
from app.schemas.listings import (
    MarketCheckIn,
    MarketItem,
    MarketList,
    MarketOut,
    MarketStatusIn,
    RequirementIn,
)
from app.services import countries as svc
from app.services import markets

router = APIRouter(prefix="/admin", tags=["admin"])

CountriesManage = Annotated[Principal, Depends(require_permission("platform.countries.manage"))]


@router.get("/countries", response_model=AdminCountryList)
async def list_countries(uow: Uow, principal: CountriesManage) -> dict[str, Any]:
    """Every country Diyneco knows, whether it takes signups, and how many hotels it has."""
    return {"data": await svc.admin_list(uow)}


@router.put("/countries/{code}", response_model=AdminCountryOut)
async def put_country(
    code: CountryCode, body: CountryPut, request: Request, uow: Uow, principal: CountriesManage, _s: StepUp
) -> dict[str, Any]:
    """Switches signups on or off for a country. Existing hotels are never affected."""
    return await svc.set_operational(
        uow, principal.platform_actor(request), code, body.operational, body.reason
    )


# --- Markets (D102): the marketplace gate and launch checklist per country -------------------


@router.get("/markets", response_model=MarketList)
async def list_markets(uow: Uow, principal: CountriesManage) -> dict[str, Any]:
    return {"data": await markets.overview(uow)}


@router.get("/markets/{code}", response_model=MarketOut)
async def get_market(code: CountryCode, uow: Uow, principal: CountriesManage) -> dict[str, Any]:
    return await markets.detail(uow, code)


@router.put("/markets/{code}/status", response_model=MarketOut)
async def put_market_status(
    code: CountryCode,
    body: MarketStatusIn,
    request: Request,
    uow: Uow,
    principal: CountriesManage,
    _s: StepUp,
) -> dict[str, Any]:
    """closed -> listing -> live. Live needs every launch check and a confirmed document list."""
    return await markets.set_status(uow, principal.platform_actor(request), code, body.status, body.reason)


@router.put("/markets/{code}/checks/{item}", response_model=MarketOut)
async def put_market_check(
    code: CountryCode,
    item: MarketItem,
    body: MarketCheckIn,
    request: Request,
    uow: Uow,
    principal: CountriesManage,
    _s: StepUp,
) -> dict[str, Any]:
    return await markets.set_check(uow, principal.platform_actor(request), code, item, body.done, body.note)


@router.post("/markets/{code}/requirements", response_model=MarketOut)
async def add_requirement(
    code: CountryCode, body: RequirementIn, request: Request, uow: Uow, principal: CountriesManage, _s: StepUp
) -> dict[str, Any]:
    return await markets.put_requirement(
        uow, principal.platform_actor(request), code, body.model_dump(), None
    )


@router.put("/markets/{code}/requirements/{requirement_id}", response_model=MarketOut)
async def edit_requirement(
    code: CountryCode,
    requirement_id: uuid.UUID,
    body: RequirementIn,
    request: Request,
    uow: Uow,
    principal: CountriesManage,
    _s: StepUp,
) -> dict[str, Any]:
    actor = principal.platform_actor(request)
    return await markets.put_requirement(uow, actor, code, body.model_dump(), requirement_id)


@router.delete("/markets/{code}/requirements/{requirement_id}", response_model=MarketOut)
async def remove_requirement(
    code: CountryCode,
    requirement_id: uuid.UUID,
    request: Request,
    uow: Uow,
    principal: CountriesManage,
    _s: StepUp,
) -> dict[str, Any]:
    return await markets.delete_requirement(uow, principal.platform_actor(request), code, requirement_id)


@router.post("/markets/{code}/requirements/confirm", response_model=MarketOut)
async def confirm_requirements(
    code: CountryCode, request: Request, uow: Uow, principal: CountriesManage, _s: StepUp
) -> dict[str, Any]:
    """Marks the country's document list as reviewed (no longer a draft)."""
    return await markets.confirm_requirements(uow, principal.platform_actor(request), code)


# --- Country charges (D103) -------------------------------------------------------------------


@router.get("/markets/{code}/charges", response_model=ChargeList)
async def list_charges(code: CountryCode, uow: Uow, principal: CountriesManage) -> dict[str, Any]:
    return {"data": await markets.list_charges(uow, code)}


@router.post("/markets/{code}/charges", status_code=201, response_model=ChargeOut)
async def add_charge(
    code: CountryCode, body: ChargeIn, request: Request, uow: Uow, principal: CountriesManage, _s: StepUp
) -> dict[str, Any]:
    """Adds a levy or accommodation tax as a draft; it applies to quotes once confirmed."""
    return await markets.add_charge(uow, principal.platform_actor(request), code, body.model_dump())


@router.post("/markets/{code}/charges/{charge_id}/confirm", response_model=ChargeOut)
async def confirm_charge(
    code: CountryCode,
    charge_id: uuid.UUID,
    request: Request,
    uow: Uow,
    principal: CountriesManage,
    _s: StepUp,
) -> dict[str, Any]:
    return await markets.confirm_charge(uow, principal.platform_actor(request), code, charge_id)


@router.delete("/markets/{code}/charges/{charge_id}", status_code=204)
async def remove_charge(
    code: CountryCode,
    charge_id: uuid.UUID,
    request: Request,
    uow: Uow,
    principal: CountriesManage,
    _s: StepUp,
) -> Response:
    await markets.remove_charge(uow, principal.platform_actor(request), code, charge_id)
    return Response(status_code=204)
