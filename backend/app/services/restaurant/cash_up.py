"""Tills and cash-up (D117). Everyone who takes money runs their own till: an opening float, what
goes in and out, and a count at the end. The count is blind: the person counting is not told
what the till should hold until they have entered what it does hold. A manager who is not that
person approves it. Payments and movements are append-only, so a till can be recomputed."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.restaurant import Check, CheckPayment, TillMovement, TillShift
from app.repositories.hotels import HotelRepository
from app.services import reservations as engine
from app.services.pricing import money
from app.services.restaurant import team


async def lock_shift(s: AsyncSession, ctx: TenantContext, shift_id: uuid.UUID) -> TillShift:
    row = (
        await s.execute(
            select(TillShift)
            .where(TillShift.hotel_id == ctx.hotel_id, TillShift.id == shift_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("NOT_FOUND")
    return row


async def own_open_shift(s: AsyncSession, ctx: TenantContext, outlet_id: uuid.UUID) -> TillShift:
    row = (
        await s.execute(
            select(TillShift)
            .where(
                TillShift.hotel_id == ctx.hotel_id,
                TillShift.outlet_id == outlet_id,
                TillShift.user_id == ctx.actor_id,
                TillShift.status == "open",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("PRECONDITION_FAILED", "Open your till before taking money.")
    return row


async def _sums(s: AsyncSession, ctx: TenantContext, shift_id: uuid.UUID) -> dict[str, int]:
    out = dict.fromkeys(
        ("cash", "card_terminal", "tips", "paid_in", "paid_out", "safe_drop", "tip_payout"), 0
    )
    for method, amount, tips in (
        await s.execute(
            select(CheckPayment.method, func.sum(CheckPayment.amount_minor), func.sum(CheckPayment.tip_minor))
            .where(CheckPayment.hotel_id == ctx.hotel_id, CheckPayment.shift_id == shift_id)
            .group_by(CheckPayment.method)
        )
    ).all():
        out[method] = int(amount + tips)
        out["tips"] += int(tips)
    for kind, amount in (
        await s.execute(
            select(TillMovement.kind, func.sum(TillMovement.amount_minor))
            .where(TillMovement.hotel_id == ctx.hotel_id, TillMovement.shift_id == shift_id)
            .group_by(TillMovement.kind)
        )
    ).all():
        out[kind] = int(amount)
    return out


def _cash(shift: TillShift, x: dict[str, int]) -> int:
    return shift.float_minor + x["cash"] + x["paid_in"] - x["paid_out"] - x["safe_drop"] - x["tip_payout"]


async def _payload(s: AsyncSession, ctx: TenantContext, row: TillShift, *, manager: bool) -> dict[str, Any]:
    x = await _sums(s, ctx, row.id)
    c = row.currency
    people = await team.names(s, [row.user_id, row.approved_by])
    counted = row.status != "open"
    show = counted or manager  # blind count
    expected_cash = row.expected_cash_minor if counted else _cash(row, x)
    expected_card = row.expected_card_minor if counted else x["card_terminal"]
    moves = (
        await s.execute(
            select(TillMovement)
            .where(TillMovement.hotel_id == ctx.hotel_id, TillMovement.shift_id == row.id)
            .order_by(TillMovement.created_at)
        )
    ).scalars()

    def m(v: int | None, visible: bool = True) -> dict[str, Any] | None:
        return money(v, c) if visible and v is not None else None

    return {
        "id": row.id,
        "outlet_id": row.outlet_id,
        "user": {"id": row.user_id, "name": people.get(row.user_id, "")},
        "status": row.status,
        "opened_at": row.created_at,
        "float": money(row.float_minor, c),
        "movements": [
            {"kind": v.kind, "amount": money(v.amount_minor, c), "reason": v.reason, "at": v.created_at}
            for v in moves
        ],
        "tips": m(x["tips"], show),
        "expected_cash": m(expected_cash, show),
        "expected_card": m(expected_card, show),
        "counted_cash": m(row.counted_cash_minor),
        "counted_card": m(row.counted_card_minor),
        "cash_difference": m((row.counted_cash_minor or 0) - (row.expected_cash_minor or 0), counted),
        "card_difference": m((row.counted_card_minor or 0) - (row.expected_card_minor or 0), counted),
        "note": row.note,
        "counted_at": row.counted_at,
        "approved_by": people.get(row.approved_by) if row.approved_by else None,
        "approved_at": row.approved_at,
        "approval_note": row.approval_note,
    }


async def _get(uow: UnitOfWork, ctx: TenantContext, shift_id: uuid.UUID, manager: bool) -> dict[str, Any]:
    row = (
        await uow.session.execute(
            select(TillShift)
            .where(TillShift.hotel_id == ctx.hotel_id, TillShift.id == shift_id)
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    return await _payload(uow.session, ctx, row, manager=manager)


async def list_shifts(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, *, manager: bool
) -> list[dict[str, Any]]:
    """A manager sees everyone's tills; everyone else their own."""
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    q = select(TillShift).where(TillShift.hotel_id == ctx.hotel_id, TillShift.outlet_id == outlet_id)
    if not manager:
        q = q.where(TillShift.user_id == ctx.actor_id)
    rows = list((await s.execute(q.order_by(TillShift.created_at.desc()).limit(60))).scalars())
    return [await _payload(s, ctx, r, manager=manager) for r in rows]


def _in(amount: dict[str, Any], currency: str) -> int:
    if amount["currency"] != currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the hotel's currency.")
    return int(amount["amount_minor"])


async def open_shift(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, float_: dict[str, Any], *, manager: bool
) -> dict[str, Any]:
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    settings = await HotelRepository(s, ctx).get_settings()
    if settings is None:
        raise AppError("NOT_FOUND")
    values = {"float_minor": _in(float_, settings.currency), "currency": settings.currency}
    try:
        async with s.begin_nested():
            shift_id = (
                await s.execute(
                    insert(TillShift)
                    .values(hotel_id=ctx.hotel_id, outlet_id=outlet_id, user_id=ctx.actor_id, **values)
                    .returning(TillShift.id)
                )
            ).scalar_one()
    except IntegrityError as e:
        raise AppError("INVALID_TRANSITION", "You already have a till open here.") from e
    await write_audit(s, ctx, "till.open", "till_shift", shift_id, new_value=values)
    return await _get(uow, ctx, shift_id, manager)


async def add_movement(
    s: AsyncSession, ctx: TenantContext, shift: TillShift, kind: str, amount: int, reason: str
) -> uuid.UUID:
    """Cash can only leave a till that holds it."""
    if amount <= 0:
        raise AppError("AMOUNT_INVALID", "Enter an amount.")
    if kind != "paid_in" and amount > _cash(shift, await _sums(s, ctx, shift.id)):
        raise AppError("AMOUNT_INVALID", "There is not that much cash in this till.")
    movement_id = (
        await s.execute(
            insert(TillMovement)
            .values(
                hotel_id=ctx.hotel_id,
                shift_id=shift.id,
                kind=kind,
                amount_minor=amount,
                reason=reason,
                created_by=ctx.actor_id,
            )
            .returning(TillMovement.id)
        )
    ).scalar_one()
    await write_audit(
        s, ctx, f"till.{kind}", "till_shift", shift.id, new_value={"amount_minor": amount}, reason=reason
    )
    return movement_id


async def _mine(s: AsyncSession, ctx: TenantContext, shift_id: uuid.UUID, manager: bool) -> TillShift:
    shift = await lock_shift(s, ctx, shift_id)
    if shift.user_id != ctx.actor_id and not manager:
        raise AppError("NOT_FOUND")
    if shift.status != "open":
        raise AppError("INVALID_TRANSITION", "This till is already cashed up.")
    return shift


async def move_cash(
    uow: UnitOfWork, ctx: TenantContext, shift_id: uuid.UUID, body: dict[str, Any], *, manager: bool
) -> dict[str, Any]:
    shift = await _mine(uow.session, ctx, shift_id, manager)
    await add_movement(
        uow.session, ctx, shift, body["kind"], _in(body["amount"], shift.currency), body["reason"]
    )
    return await _get(uow, ctx, shift_id, manager)


async def count(
    uow: UnitOfWork, ctx: TenantContext, shift_id: uuid.UUID, body: dict[str, Any], *, manager: bool
) -> dict[str, Any]:
    """Cash-up. A difference is recorded as it is, for the manager to see; it is never hidden."""
    s = uow.session
    shift = await _mine(s, ctx, shift_id, manager)
    still = (
        await s.execute(
            select(func.count())
            .select_from(Check)
            .where(
                Check.hotel_id == ctx.hotel_id,
                Check.outlet_id == shift.outlet_id,
                Check.server_id == shift.user_id,
                Check.status == "open",
            )
        )
    ).scalar_one()
    if still:
        raise AppError(
            "OPEN_ORDERS",
            f"There are {still} open bills on this name. Close them or hand them to a colleague first.",
            details={"open_bills": still},
        )
    x = await _sums(s, ctx, shift.id)
    values = {
        "expected_cash_minor": _cash(shift, x),
        "counted_cash_minor": _in(body["counted_cash"], shift.currency),
        "expected_card_minor": x["card_terminal"],
        "counted_card_minor": _in(body["counted_card"], shift.currency),
    }
    await s.execute(
        update(TillShift)
        .where(TillShift.hotel_id == ctx.hotel_id, TillShift.id == shift.id)
        .values(status="counted", counted_at=datetime.now(UTC), note=body.get("note"), **values)
    )
    await write_audit(s, ctx, "till.count", "till_shift", shift.id, new_value=values, reason=body.get("note"))
    return await _get(uow, ctx, shift_id, manager)


async def approve(
    uow: UnitOfWork, ctx: TenantContext, shift_id: uuid.UUID, note: str | None
) -> dict[str, Any]:
    s = uow.session
    shift = await lock_shift(s, ctx, shift_id)
    if shift.status != "counted":
        raise AppError("INVALID_TRANSITION", "Only a counted till can be approved.")
    if shift.user_id == ctx.actor_id:
        raise AppError("SELF_APPROVAL", "Someone else has to approve your till.")
    off = (
        shift.counted_cash_minor != shift.expected_cash_minor
        or shift.counted_card_minor != shift.expected_card_minor
    )
    note = (note or "").strip() or None
    if off and note is None:
        raise AppError("REASON_REQUIRED", "This till does not balance. Say how it was resolved.")
    await s.execute(
        update(TillShift)
        .where(TillShift.hotel_id == ctx.hotel_id, TillShift.id == shift.id)
        .values(
            status="approved", approved_by=ctx.actor_id, approved_at=datetime.now(UTC), approval_note=note
        )
    )
    await write_audit(
        s, ctx, "till.approve", "till_shift", shift.id, reason=note, new_value={"balanced": not off}
    )
    return await _get(uow, ctx, shift_id, True)
