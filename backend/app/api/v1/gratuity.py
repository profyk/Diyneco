"""Tip and service rules: a property's own, and Diyneco's defaults (D119)."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request

from app.api.deps import Principal, Uow, require_permission
from app.schemas.gratuity import Area, GratuityIn, GratuityList
from app.services import gratuity as svc

router = APIRouter(tags=["gratuity"])

Read = Annotated[Principal, Depends(require_permission("settings.read"))]
Manage = Annotated[Principal, Depends(require_permission("settings.update"))]
Metrics = Annotated[Principal, Depends(require_permission("platform.metrics"))]
Billing = Annotated[Principal, Depends(require_permission("platform.billing.manage"))]


def _list(rules: dict[str, svc.Rule]) -> dict[str, Any]:
    return {"data": [rules[a].payload() for a in svc.AREAS if a in rules]}


@router.get("/gratuities", response_model=GratuityList)
async def rules(request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return _list(await svc.rules(uow.session, principal.tenant(request)))


@router.put("/gratuities/{area}", response_model=GratuityList)
async def set_rule(
    area: Area, body: GratuityIn, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    """New orders and bills use it; amounts already on a bill stay as they are."""
    return _list(await svc.set_rule(uow, principal.tenant(request), area, body.model_dump()))


@router.delete("/gratuities/{area}", response_model=GratuityList)
async def use_default(area: Area, request: Request, uow: Uow, principal: Manage) -> dict[str, Any]:
    return _list(await svc.set_rule(uow, principal.tenant(request), area, None))


@router.get("/admin/gratuities", response_model=GratuityList)
async def defaults(uow: Uow, principal: Metrics) -> dict[str, Any]:
    return _list(await svc.defaults(uow.session))


@router.put("/admin/gratuities/{area}", response_model=GratuityList)
async def set_default(
    area: Area, body: GratuityIn, request: Request, uow: Uow, principal: Billing
) -> dict[str, Any]:
    """The rule for every property that has not set its own."""
    return _list(await svc.set_default(uow, principal.platform_actor(request), area, body.model_dump()))
