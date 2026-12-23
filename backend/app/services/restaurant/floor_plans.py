"""Floor plans and their levels (D116).

A floor plan is a drawing: tables (each standing for one bookable resource), walls, stairs, zones
and labels on a canvas, on one level of the building. Saving always writes a new, unchangeable
version, so a reservation keeps the plan it was made on. The drawing never decides availability:
that stays with the reservation engine and the database trigger behind it (D115).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.reservations import BookableResource, FloorPlan, FloorPlanVersion
from app.services import reservations as engine

LEVEL_NAMES = {-1: "Downstairs", 0: "Ground floor", 1: "Upstairs"}


def level_name(level: int) -> str:
    return LEVEL_NAMES.get(level) or (f"Basement {-level}" if level < 0 else f"Floor {level}")


async def _plan(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID, plan_id: uuid.UUID) -> FloorPlan:
    p = (
        await s.execute(
            select(FloorPlan)
            .where(
                FloorPlan.hotel_id == ctx.hotel_id,
                FloorPlan.outlet_id == outlet_id,
                FloorPlan.id == plan_id,
                FloorPlan.deleted_at.is_(None),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if p is None:
        raise AppError("NOT_FOUND")
    return p


def _payload(p: FloorPlan, v: FloorPlanVersion, tables: set[uuid.UUID]) -> dict[str, Any]:
    """The drawing without tables that have since been removed from the outlet."""
    objects = [o for o in v.objects if o["kind"] != "table" or uuid.UUID(str(o.get("resource_id"))) in tables]
    return {
        "id": p.id,
        "outlet_id": p.outlet_id,
        "name": p.name,
        "level": p.level,
        "level_name": level_name(p.level),
        "sort_order": p.sort_order,
        "version_id": v.id,
        "number": v.number,
        "width": v.width,
        "height": v.height,
        "objects": objects,
        "saved_at": v.created_at,
    }


async def plans_of(
    s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID, resources: list[BookableResource]
) -> list[dict[str, Any]]:
    rows = (
        await s.execute(
            select(FloorPlan, FloorPlanVersion)
            .join(FloorPlanVersion, FloorPlanVersion.id == FloorPlan.current_version_id)
            .where(
                FloorPlan.hotel_id == ctx.hotel_id,
                FloorPlan.outlet_id == outlet_id,
                FloorPlan.deleted_at.is_(None),
            )
            .order_by(FloorPlan.level, FloorPlan.sort_order, FloorPlan.name)
        )
    ).all()
    tables = {r.id for r in resources}
    return [_payload(p, v, tables) for p, v in rows]


async def list_plans(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID) -> list[dict[str, Any]]:
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    return await plans_of(s, ctx, outlet_id, await engine._resources(s, ctx, outlet_id))


def _check_objects(
    body: dict[str, Any], resources: list[BookableResource], elsewhere: dict[uuid.UUID, str]
) -> list[dict[str, Any]]:
    labels = {r.id: r.label for r in resources}
    seen: set[uuid.UUID] = set()
    out = []
    for i, o in enumerate(body["objects"]):
        field = f"objects.{i}"
        if o["x"] + o["w"] > body["width"] or o["y"] + o["h"] > body["height"]:
            raise engine._field_error(field, "Everything must sit inside the plan.")
        rid = o.get("resource_id")
        if o["kind"] == "table":
            if rid not in labels:
                raise engine._field_error(field, "Each table on the plan must be a table of this outlet.")
            if rid in seen:
                raise engine._field_error(field, f"{labels[rid]} is on the plan twice.")
            if rid in elsewhere:
                raise engine._field_error(field, f"{labels[rid]} is already on the plan {elsewhere[rid]}.")
            seen.add(rid)
        elif rid is not None:
            raise engine._field_error(field, "Only tables stand for something guests can book.")
        out.append({**o, "resource_id": str(rid) if rid else None})
    return out


async def put_plan(
    uow: UnitOfWork,
    ctx: TenantContext,
    outlet_id: uuid.UUID,
    plan_id: uuid.UUID | None,
    body: dict[str, Any],
) -> dict[str, Any]:
    """Saves the drawing as a new version. `base_version` is the version the editor started
    from: if someone else saved in between, nothing is overwritten."""
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    resources = await engine._resources(s, ctx, outlet_id)
    p = await _plan(s, ctx, outlet_id, plan_id) if plan_id else None
    elsewhere = {
        uuid.UUID(o["resource_id"]): other["name"]
        for other in await plans_of(s, ctx, outlet_id, resources)
        if other["id"] != plan_id
        for o in other["objects"]
        if o["kind"] == "table"
    }
    objects = _check_objects(body, resources, elsewhere)
    values: dict[str, Any] = {"name": body["name"].strip()}
    for k in ("sort_order", "level"):
        if body.get(k) is not None:
            values[k] = body[k]
    try:
        async with s.begin_nested():
            if p is None:
                p = (
                    await s.execute(
                        insert(FloorPlan)
                        .values(hotel_id=ctx.hotel_id, outlet_id=outlet_id, **values)
                        .returning(FloorPlan)
                    )
                ).scalar_one()
                number = 1
            else:
                last = (
                    await s.execute(
                        select(func.max(FloorPlanVersion.number)).where(
                            FloorPlanVersion.hotel_id == ctx.hotel_id,
                            FloorPlanVersion.floor_plan_id == p.id,
                        )
                    )
                ).scalar_one() or 0
                if body.get("base_version") != last:
                    raise AppError(
                        "PRECONDITION_FAILED",
                        "Someone else changed this plan. Reload it, then make your change again.",
                        details={"current_version": last},
                    )
                number = last + 1
            v = (
                await s.execute(
                    insert(FloorPlanVersion)
                    .values(
                        hotel_id=ctx.hotel_id,
                        floor_plan_id=p.id,
                        number=number,
                        width=body["width"],
                        height=body["height"],
                        objects=objects,
                        created_by=ctx.actor_id,
                    )
                    .returning(FloorPlanVersion)
                )
            ).scalar_one()
            p = (
                await s.execute(
                    update(FloorPlan)
                    .where(FloorPlan.hotel_id == ctx.hotel_id, FloorPlan.id == p.id)
                    .values(**values, current_version_id=v.id, version=FloorPlan.version + 1)
                    .returning(FloorPlan)
                    .execution_options(populate_existing=True)
                )
            ).scalar_one()
    except IntegrityError as e:
        raise engine._field_error("name", "Another plan here already has this name.") from e
    await write_audit(
        s,
        ctx,
        "floor_plan.save",
        "floor_plan",
        p.id,
        new_value={"name": p.name, "number": v.number, "objects": len(objects)},
    )
    return _payload(p, v, {r.id for r in resources})


async def delete_plan(uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, plan_id: uuid.UUID) -> None:
    """Removes the drawing only; its tables and reservations are untouched."""
    s = uow.session
    p = await _plan(s, ctx, outlet_id, plan_id)
    await s.execute(
        update(FloorPlan)
        .where(FloorPlan.hotel_id == ctx.hotel_id, FloorPlan.id == p.id)
        .values(deleted_at=datetime.now(UTC), version=FloorPlan.version + 1)
    )
    await write_audit(s, ctx, "floor_plan.delete", "floor_plan", p.id)


async def public_plans(uow: UnitOfWork, slug: str, outlet_id: uuid.UUID) -> list[dict[str, Any]]:
    """The drawing guests choose a table on. Tables not offered online are drawn but cannot be
    chosen. Empty where the restaurant picks the table itself."""
    s = uow.session
    ctx = await engine._in_property(s, slug)
    o = await engine._outlet(s, ctx, outlet_id, published=True)
    plans: list[dict[str, Any]] = []
    if o.guest_selects_resource:
        resources = await engine._resources(s, ctx, o.id)
        labels = {str(r.id): r.label for r in resources}
        online = {str(r.id) for r in resources if r.online}
        for p in await plans_of(s, ctx, o.id, resources):
            objects = []
            for x in p["objects"]:
                rid = x.get("resource_id")
                objects.append(
                    {
                        **x,
                        "label": labels.get(rid) if x["kind"] == "table" else x.get("label"),
                        "resource_id": rid if rid in online else None,
                    }
                )
            plans.append({**p, "objects": objects})
    await set_tenant(s, None)
    return plans
