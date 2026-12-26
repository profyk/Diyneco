"""The worker's part of online payments (D121): every payment and refund still waiting for a
provider's answer is asked about again, so a closed browser or a lost notice never loses money."""

from __future__ import annotations

import logging
import uuid

from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.online_payments import GuestPayment
from app.services import booking_payments
from app.services.online_payments import refunds, settle
from app.services.online_payments.connections import Deps

log = logging.getLogger("diyneco.online_payments")


async def run(deps: Deps, sessionmaker: async_sessionmaker[AsyncSession], limit: int = 20) -> int:
    async with sessionmaker() as s, s.begin():
        due = (await s.execute(text("SELECT * FROM app.online_payments_due(:n)"), {"n": limit})).all()
    for kind, hotel_id, item_id in due:
        try:
            await _one(deps, sessionmaker, kind, hotel_id, item_id)
        except Exception:  # one property's trouble never holds up the others
            log.exception("online %s %s failed", kind, item_id)
    return len(due)


async def _one(
    deps: Deps,
    sessionmaker: async_sessionmaker[AsyncSession],
    kind: str,
    hotel_id: uuid.UUID,
    item_id: uuid.UUID,
) -> None:
    ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="worker")
    async with sessionmaker() as s:
        uow = UnitOfWork(session=s, sessionmaker=sessionmaker)
        async with s.begin():
            await set_tenant(s, hotel_id)
            if kind == "refund":
                await refunds.advance(deps, uow, ctx, item_id)
            elif kind == "booking":
                await booking_payments.refresh(deps, uow, ctx, item_id)
            else:
                p = (
                    await s.execute(
                        select(GuestPayment).where(
                            GuestPayment.hotel_id == hotel_id, GuestPayment.id == item_id
                        )
                    )
                ).scalar_one()
                await settle.refresh(deps, uow, ctx, p)
        await uow.run_after_commit()
