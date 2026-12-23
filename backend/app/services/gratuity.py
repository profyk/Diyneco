"""Service and tips for staff (D119).

One rule per area: room_service, restaurant (bars included), extras (spa, activities and other
services). A rule is one of
  included  a percentage added as its own line, shown to the guest before they order
  ask       nothing is added; the guest is invited to leave a tip of their choice
  off       neither
Diyneco sets the defaults in the admin panel; a property can set its own, which wins. A rule
applies to new orders and bills only: amounts already on a bill never change with it.

Included service is a charge the guest owes, so it carries VAT like the line it belongs to. It
is always kept apart from the price of the food and from voluntary tips.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit, write_platform_audit
from app.billing.vat import div_half_up, vat_included
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.gratuity import GratuityDefault, GratuityRule

AREAS = ("room_service", "restaurant", "extras")


@dataclass(frozen=True)
class Rule:
    area: str
    mode: str
    percent_bp: int
    suggested_bp: list[int]
    own: bool = False  # the property's own rule, not Diyneco's default

    def payload(self) -> dict[str, Any]:
        return {
            "area": self.area,
            "mode": self.mode,
            "percent_bp": self.percent_bp,
            "suggested_bp": self.suggested_bp,
            "own": self.own,
        }


def on(line_total_minor: int, bp: int, vat_rate_bp: int) -> tuple[int, int]:
    """(service, VAT inside it) for one line. Worked out line by line, so taking a line off a
    bill takes exactly its service off too."""
    service = div_half_up(line_total_minor * bp, 10000) if bp else 0
    return service, vat_included(service, vat_rate_bp)


async def defaults(s: AsyncSession) -> dict[str, Rule]:
    rows = (await s.execute(select(GratuityDefault))).scalars()
    return {r.area: Rule(r.area, r.mode, r.percent_bp, list(r.suggested_bp)) for r in rows}


async def rules(s: AsyncSession, ctx: TenantContext) -> dict[str, Rule]:
    out = await defaults(s)
    own = (await s.execute(select(GratuityRule).where(GratuityRule.hotel_id == ctx.hotel_id))).scalars()
    for r in own:
        out[r.area] = Rule(r.area, r.mode, r.percent_bp, list(r.suggested_bp), own=True)
    return out


async def rule(s: AsyncSession, ctx: TenantContext, area: str) -> Rule:
    return (await rules(s, ctx)).get(area) or Rule(area, "off", 0, [])


def _values(area: str, body: dict[str, Any]) -> dict[str, Any]:
    if area not in AREAS:
        raise AppError("NOT_FOUND")
    mode, percent = body["mode"], body.get("percent_bp") or 0
    if mode == "included" and area == "extras":
        raise AppError("VALIDATION_FAILED", "Tips for spa, activities and other services are optional.")
    if (mode == "included") != (percent > 0):
        raise AppError("VALIDATION_FAILED", "Give a percentage when service is included, and only then.")
    suggested = sorted(set(body.get("suggested_bp") or [])) if mode == "ask" else []
    return {"mode": mode, "percent_bp": percent, "suggested_bp": suggested}


async def set_rule(
    uow: UnitOfWork, ctx: TenantContext, area: str, body: dict[str, Any] | None
) -> dict[str, Rule]:
    """A property's own rule; None goes back to Diyneco's default."""
    s = uow.session
    old = await rule(s, ctx, area)
    if body is None:
        await s.execute(
            delete(GratuityRule).where(GratuityRule.hotel_id == ctx.hotel_id, GratuityRule.area == area)
        )
    else:
        values = {**_values(area, body), "updated_by": ctx.actor_id}
        await s.execute(
            insert(GratuityRule)
            .values(hotel_id=ctx.hotel_id, area=area, **values)
            .on_conflict_do_update(index_elements=["hotel_id", "area"], set_=values)
        )
    new = await rule(s, ctx, area)
    await write_audit(
        s, ctx, "gratuity.rule", "hotel", ctx.hotel_id, old_value=old.payload(), new_value=new.payload()
    )
    return await rules(s, ctx)


async def set_default(
    uow: UnitOfWork, actor: dict[str, Any], area: str, body: dict[str, Any]
) -> dict[str, Rule]:
    s = uow.session
    old = (await defaults(s)).get(area)
    values = {**_values(area, body), "updated_by": actor["actor_id"]}
    await s.execute(update(GratuityDefault).where(GratuityDefault.area == area).values(**values))
    out = await defaults(s)
    await write_platform_audit(
        s,
        **actor,
        action="gratuity.default",
        entity_type="gratuity_default",
        entity_id=None,
        new_value={"old": old.payload() if old else None, "new": out[area].payload()},
    )
    return out
