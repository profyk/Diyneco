"""Commission statement and accommodation dashboard for hotels; commission rules, promotions and
marketplace figures for Diyneco staff (D110)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import Principal, StepUp, Uow, require_permission
from app.schemas.commission import (
    AccommodationKpis,
    MarketplaceMetrics,
    PromotionIn,
    PromotionList,
    PromotionOut,
    RuleIn,
    RuleList,
    RuleOut,
    StatementOut,
)
from app.services import commission as svc

router = APIRouter(tags=["commission"])
admin_router = APIRouter(prefix="/admin", tags=["admin-commission"])

ReportsRead = Annotated[Principal, Depends(require_permission("reports.read"))]
ReportsFinance = Annotated[Principal, Depends(require_permission("reports.finance"))]
Billing = Annotated[Principal, Depends(require_permission("platform.billing.manage"))]
BillingRead = Annotated[Principal, Depends(require_permission("platform.billing.read"))]
Metrics = Annotated[Principal, Depends(require_permission("platform.metrics"))]
From = Annotated[date, Query(alias="from")]
To = Annotated[date, Query(alias="to")]


@router.get("/reports/commission", response_model=StatementOut, response_model_by_alias=True)
async def commission_statement(
    request: Request, uow: Uow, principal: ReportsFinance, month: date
) -> dict[str, Any]:
    """Marketplace commission for the month containing `month`: one line per completed stay."""
    return await svc.statement(uow, principal.tenant(request), month)


@router.get("/reports/accommodation", response_model=AccommodationKpis, response_model_by_alias=True)
async def accommodation(
    request: Request, uow: Uow, principal: ReportsRead, start: From, end: To
) -> dict[str, Any]:
    """Occupancy, ADR, RevPAR, revenue, bookings by channel and cancellation rate."""
    return await svc.accommodation_kpis(uow, principal.tenant(request), start, end)


@admin_router.get("/commission/rules", response_model=RuleList)
async def rules(uow: Uow, principal: BillingRead) -> dict[str, Any]:
    return {"data": await svc.rules(uow)}


@admin_router.post("/commission/rules", status_code=201, response_model=RuleOut)
async def add_rule(
    body: RuleIn, request: Request, uow: Uow, principal: Billing, _s: StepUp
) -> dict[str, Any]:
    return await svc.add_rule(uow, principal.platform_actor(request), body.model_dump())


@admin_router.get("/promotions", response_model=PromotionList)
async def promotions(uow: Uow, principal: BillingRead) -> dict[str, Any]:
    return {"data": await svc.promotions(uow)}


@admin_router.post("/promotions", status_code=201, response_model=PromotionOut)
async def add_promotion(
    body: PromotionIn, request: Request, uow: Uow, principal: Billing, _s: StepUp
) -> dict[str, Any]:
    return await svc.add_promotion(uow, principal.platform_actor(request), body.model_dump())


@admin_router.delete("/promotions/{promotion_id}", status_code=204)
async def cancel_promotion(
    promotion_id: uuid.UUID, request: Request, uow: Uow, principal: Billing, _s: StepUp
) -> Response:
    await svc.cancel_promotion(uow, principal.platform_actor(request), promotion_id)
    return Response(status_code=204)


@admin_router.get("/marketplace/metrics", response_model=MarketplaceMetrics, response_model_by_alias=True)
async def metrics(uow: Uow, principal: Metrics, start: From, end: To) -> dict[str, Any]:
    return await svc.marketplace_metrics(uow, start, end)
