"""Waiter tips (D117). Each person's tips are a ledger: earned on their bills, shared with
colleagues (kitchen, bar, runners), and paid out. Tips are never revenue."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import func, insert, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing.folio import business_date
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.restaurant import TipEntry
from app.services import reservations as engine
from app.services.pricing import money
from app.services.restaurant import cash_up, team
from app.services.restaurant.checks import settings_of


async def _lock(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID) -> None:
    """One change to an outlet's tips at a time, so nobody is paid the same tips twice."""
    await s.execute(
        text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"),
        {"k": f"tips:{ctx.hotel_id}:{outlet_id}"},
    )


async def _balance(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID, user_id: uuid.UUID) -> int:
    return int(
        (
            await s.execute(
                select(func.coalesce(func.sum(TipEntry.amount_minor), 0)).where(
                    TipEntry.hotel_id == ctx.hotel_id,
                    TipEntry.outlet_id == outlet_id,
                    TipEntry.user_id == user_id,
                )
            )
        ).scalar_one()
    )


async def balances(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, *, manager: bool
) -> dict[str, Any]:
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    currency = (await settings_of(s, ctx)).currency
    q = select(TipEntry).where(TipEntry.hotel_id == ctx.hotel_id, TipEntry.outlet_id == outlet_id)
    sums = select(TipEntry.user_id, TipEntry.kind, func.sum(TipEntry.amount_minor)).where(
        TipEntry.hotel_id == ctx.hotel_id, TipEntry.outlet_id == outlet_id
    )
    if not manager:
        q = q.where(TipEntry.user_id == ctx.actor_id)
        sums = sums.where(TipEntry.user_id == ctx.actor_id)
    people: dict[uuid.UUID, dict[str, int]] = {}
    for user_id, kind, amount in (await s.execute(sums.group_by(TipEntry.user_id, TipEntry.kind))).all():
        p = people.setdefault(user_id, {"earned": 0, "shared": 0, "paid": 0})
        group = {"earned": "earned", "reversed": "earned", "paid_out": "paid"}.get(kind, "shared")
        p[group] += int(amount)
    entries = list(
        (await s.execute(q.order_by(TipEntry.created_at.desc(), TipEntry.id.desc()).limit(100))).scalars()
    )
    who = await team.names(s, [*people, *(e.user_id for e in entries)])
    return {
        "people": sorted(
            (
                {
                    "user": {"id": i, "name": who.get(i, "")},
                    "earned": money(p["earned"], currency),
                    "shared": money(p["shared"], currency),
                    "paid_out": money(-p["paid"], currency),
                    "owed": money(sum(p.values()), currency),
                }
                for i, p in people.items()
            ),
            key=lambda x: x["user"]["name"],
        ),
        "entries": [
            {
                "user": {"id": e.user_id, "name": who.get(e.user_id, "")},
                "kind": e.kind,
                "source": e.source,
                "amount": money(e.amount_minor, e.currency),
                "paid_by": e.paid_by,
                "note": e.note,
                "at": e.created_at,
            }
            for e in entries
        ],
    }


def _in(amount: dict[str, Any], currency: str) -> int:
    if amount["currency"] != currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the hotel's currency.")
    if amount["amount_minor"] <= 0:
        raise AppError("AMOUNT_INVALID", "Enter an amount.")
    return int(amount["amount_minor"])


async def share(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, body: dict[str, Any], *, manager: bool
) -> dict[str, Any]:
    """Tips move from one person to colleagues; nothing is created or lost. A waiter may share
    their own; a manager anyone's."""
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    giver = body["from_user_id"]
    if giver != ctx.actor_id and not manager:
        raise AppError("PERMISSION_DENIED", "You can only share your own tips.")
    settings = await settings_of(s, ctx)
    shares = {x["user_id"]: _in(x["amount"], settings.currency) for x in body["shares"]}
    if len(shares) != len(body["shares"]) or giver in shares:
        raise AppError("VALIDATION_FAILED", "Name each colleague once, and not the person giving.")
    for user_id in shares:
        await team.require_member(s, ctx, user_id)
    await _lock(s, ctx, outlet_id)
    total = sum(shares.values())
    if total > await _balance(s, ctx, outlet_id, giver):
        raise AppError("AMOUNT_INVALID", "That is more than the tips still owed to this person.")
    common = {
        "hotel_id": ctx.hotel_id,
        "outlet_id": outlet_id,
        "currency": settings.currency,
        "batch_id": uuid.uuid4(),
        "note": body.get("note"),
        "business_date": business_date(settings.timezone),
        "created_by": ctx.actor_id,
    }
    await s.execute(
        insert(TipEntry),
        [{**common, "user_id": giver, "kind": "share_out", "amount_minor": -total}]
        + [{**common, "user_id": u, "kind": "share_in", "amount_minor": a} for u, a in shares.items()],
    )
    await write_audit(
        s, ctx, "tips.share", "outlet", outlet_id,
        new_value={"from": str(giver), "shares": {str(u): a for u, a in shares.items()}},
    )  # fmt: skip
    return await balances(uow, ctx, outlet_id, manager=manager)


async def pay_out(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    """A manager hands a person their tips: in cash from an open till, or through payroll."""
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    settings = await settings_of(s, ctx)
    amount, user_id = _in(body["amount"], settings.currency), body["user_id"]
    shift = None
    if body["paid_by"] == "till":
        if body.get("shift_id") is None:
            raise AppError("VALIDATION_FAILED", "Choose the till the cash comes from.")
        shift = await cash_up.lock_shift(s, ctx, body["shift_id"])
        if shift.outlet_id != outlet_id or shift.status != "open":
            raise AppError("INVALID_TRANSITION", "Choose a till that is open here.")
    await _lock(s, ctx, outlet_id)
    if amount > await _balance(s, ctx, outlet_id, user_id):
        raise AppError("AMOUNT_INVALID", "That is more than the tips still owed to this person.")
    movement_id = None
    if shift is not None:
        name = (await team.names(s, [user_id])).get(user_id, "")
        movement_id = await cash_up.add_movement(s, ctx, shift, "tip_payout", amount, f"Tips for {name}")
    await s.execute(
        insert(TipEntry).values(
            hotel_id=ctx.hotel_id,
            outlet_id=outlet_id,
            user_id=user_id,
            kind="paid_out",
            amount_minor=-amount,
            currency=settings.currency,
            movement_id=movement_id,
            paid_by=body["paid_by"],
            note=body.get("note"),
            business_date=business_date(settings.timezone),
            created_by=ctx.actor_id,
        )
    )
    await write_audit(
        s, ctx, "tips.pay_out", "outlet", outlet_id,
        new_value={"user_id": str(user_id), "amount_minor": amount, "paid_by": body["paid_by"]},
    )  # fmt: skip
    return await balances(uow, ctx, outlet_id, manager=True)
