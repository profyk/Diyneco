"""Who works the floor: names for bills, tips and tills (D117)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from typing import Any

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.tenancy import HotelUser, User

SERVES = text(
    "SELECT DISTINCT u.id, u.name FROM app.hotel_users hu JOIN app.users u ON u.id = hu.user_id "
    "JOIN app.user_roles ur ON ur.hotel_user_id = hu.id AND ur.hotel_id = hu.hotel_id "
    "JOIN app.role_permissions rp ON rp.role_id = ur.role_id "
    "WHERE hu.hotel_id = :h AND hu.status = 'active' AND u.status = 'active' "
    "AND rp.permission_code IN ('service.use', 'kitchen.update') ORDER BY u.name"
)


async def names(s: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    wanted = {i for i in ids if i is not None}
    if not wanted:
        return {}
    return {i: n for i, n in (await s.execute(select(User.id, User.name).where(User.id.in_(wanted)))).all()}


async def team(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    """Floor, bar and kitchen staff: the people a bill can be handed to or tips shared with."""
    rows = (await uow.session.execute(SERVES, {"h": ctx.hotel_id})).all()
    return [{"id": r.id, "name": r.name} for r in rows]


async def require_member(s: AsyncSession, ctx: TenantContext, user_id: uuid.UUID) -> None:
    """A colleague of this property who is still active."""
    found = (
        await s.execute(
            select(HotelUser.id).where(
                HotelUser.hotel_id == ctx.hotel_id,
                HotelUser.user_id == user_id,
                HotelUser.status == "active",
            )
        )
    ).first()
    if found is None:
        raise AppError("NOT_FOUND", "That person does not work here.")
