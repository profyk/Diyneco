"""Taking money for a bill (D117): cash, card terminal, the guest's room, or their phone
(D121). Bills can be split over any number of payments. A mistake is corrected by a
reversal, never by a change."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import func, insert, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.billing.folio import FolioLedger, Line, business_date
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import Guest, Room, Stay
from app.models.online_payments import GuestPayment
from app.models.restaurant import Check, CheckPayment, TipEntry
from app.repositories.stays import StayRepository
from app.services.restaurant import checks
from app.services.restaurant.cash_up import lock_shift, own_open_shift


def _minor(amount: dict[str, Any] | None, currency: str) -> int:
    if amount is None:
        return 0
    if amount["currency"] != currency:
        raise AppError("AMOUNT_INVALID", "Currency must match the bill's currency.")
    return int(amount["amount_minor"])


async def _guest_stay(
    s: AsyncSession, ctx: TenantContext, settings: Any, room_number: str, surname: str
) -> Stay:
    """The checked-in stay a bill may be charged to. The waiter asks for the room and the
    surname; one answer covers a wrong room and a wrong name, so neither can be probed."""
    if not settings.room_charging_enabled:
        raise AppError("ROOM_CHARGE_DISABLED", "Room charging is switched off at this hotel.")
    room_id = (
        await s.execute(
            select(Room.id).where(
                Room.hotel_id == ctx.hotel_id, Room.number == room_number.strip(), Room.deleted_at.is_(None)
            )
        )
    ).scalar_one_or_none()
    stay = await StayRepository(s, ctx).live_stay_for_room(room_id) if room_id else None
    name = ""
    if stay is not None:
        name = (
            await s.execute(
                select(Guest.full_name).where(Guest.hotel_id == ctx.hotel_id, Guest.id == stay.guest_id)
            )
        ).scalar_one()
    given = surname.casefold().split()
    if (
        stay is None
        or stay.status != "active"
        or not given
        or not name.casefold().split()[-len(given) :] == given
    ):
        raise AppError("NO_ACTIVE_STAY", "No guest with that surname is checked in to that room.")
    if stay.charges_blocked:
        raise AppError("STAY_BLOCKED", "Room charges are paused for this stay. Please contact reception.")
    return stay


async def _charge_room(s: AsyncSession, ctx: TenantContext, c: Check, stay: Stay, settings: Any) -> None:
    ledger = FolioLedger(s, ctx)
    folio = await ledger.folio_for_stay(stay.id)
    if folio is None or folio.status != "open":
        raise AppError("INVALID_TRANSITION", "This guest's bill is closed.")
    if folio.currency != c.currency:
        raise AppError("AMOUNT_INVALID", "The guest's bill is in another currency.")
    where = await checks.outlet_name(s, ctx, c.outlet_id)
    on = business_date(settings.timezone)
    items = await checks.live_items(s, ctx, c.id)
    added = [(i, *checks.service(i, c.service_bp)) for i in items]
    await ledger.post(
        folio,
        [
            Line(
                category=i.charge_category,
                description=f"{where} #{c.number}: {i.name}",
                unit_amount_minor=i.unit_price_minor,
                quantity=i.quantity,
                vat_rate_bp=i.vat_rate_bp,
                vat_minor=i.vat_minor,
                business_date=on,
            )
            for i in items
        ]
        + [
            Line(
                category="service_charge",
                description=f"{where} #{c.number}: {c.service_bp / 100:g}% service, {i.name}",
                unit_amount_minor=amount,
                quantity=1,
                vat_rate_bp=i.vat_rate_bp,
                vat_minor=vat,
                business_date=on,
            )
            for i, amount, vat in added
            if amount
        ],
    )


async def _service_for_staff(
    s: AsyncSession, ctx: TenantContext, c: Check, payment_id: uuid.UUID, on: date, *, give: bool
) -> None:
    """Once a bill is fully paid, its included service (less the VAT the property owes on it)
    goes to whoever served; if a payment is then reversed, it is taken back."""
    held = (
        await s.execute(
            select(TipEntry.user_id, func.sum(TipEntry.amount_minor))
            .join(CheckPayment, CheckPayment.id == TipEntry.payment_id)
            .where(
                TipEntry.hotel_id == ctx.hotel_id,
                CheckPayment.check_id == c.id,
                TipEntry.source == "service",
            )
            .group_by(TipEntry.user_id)
            .having(func.sum(TipEntry.amount_minor) > 0)
        )
    ).all()
    if give:
        parts = [checks.service(i, c.service_bp) for i in await checks.live_items(s, ctx, c.id)]
        moves = [(c.server_id, sum(a - v for a, v in parts))]
    else:
        moves = [(user_id, -int(amount)) for user_id, amount in held]
    for user_id, amount in moves:
        if amount:
            await s.execute(
                insert(TipEntry).values(
                    hotel_id=ctx.hotel_id,
                    outlet_id=c.outlet_id,
                    user_id=user_id,
                    kind="earned" if give else "reversed",
                    source="service",
                    amount_minor=amount,
                    currency=c.currency,
                    payment_id=payment_id,
                    business_date=on,
                    created_by=ctx.actor_id,
                )
            )


async def pay(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    c = await checks.lock_check(s, ctx, check_id)
    items = await checks.live_items(s, ctx, check_id)
    if any(i.status == "new" for i in items):
        raise AppError("OPEN_ORDERS", "Some items were not sent yet. Send them or take them off first.")
    total, paid = await checks.owed(s, ctx, check_id)
    due = total - paid
    if due <= 0:
        raise AppError("INVALID_TRANSITION", "Nothing is owed on this bill.")
    method, tip = body["method"], _minor(body.get("tip"), c.currency)
    amount = due if body.get("amount") is None else _minor(body["amount"], c.currency)
    if not 0 < amount <= due:
        raise AppError("AMOUNT_INVALID", "Enter an amount up to what is still owed. Add extra as a tip.")
    settings = await checks.settings_of(s, ctx)
    values: dict[str, Any] = {"amount_minor": amount, "tip_minor": tip}
    if method == "room_charge":
        if paid or amount != due or tip:
            raise AppError("VALIDATION_FAILED", "A room charge covers the whole bill, without a tip.")
        if not body.get("room_number") or not body.get("surname"):
            raise AppError("VALIDATION_FAILED", "Ask for the room number and the guest's surname.")
        stay = await _guest_stay(s, ctx, settings, body["room_number"], body["surname"])
        await _charge_room(s, ctx, c, stay, settings)
        values["stay_id"] = stay.id
    else:
        values["shift_id"] = (await own_open_shift(s, ctx, c.outlet_id)).id
        if method == "card_terminal":
            if not body.get("terminal_reference"):
                raise AppError("VALIDATION_FAILED", "Enter the reference printed on the card slip.")
            values["terminal_reference"] = body["terminal_reference"]
        elif body.get("tendered") is not None:
            values["tendered_minor"] = _minor(body["tendered"], c.currency)
            if values["tendered_minor"] < amount + tip:
                raise AppError("AMOUNT_INVALID", "The cash given is less than the amount and tip.")
    on = business_date(settings.timezone)
    payment_id = (
        await s.execute(
            insert(CheckPayment)
            .values(
                hotel_id=ctx.hotel_id,
                check_id=c.id,
                method=method,
                currency=c.currency,
                business_date=on,
                taken_by=ctx.actor_id,
                **values,
            )
            .returning(CheckPayment.id)
        )
    ).scalar_one()
    if tip:
        # The tip belongs to whoever serves the table, even when a colleague takes the money.
        await s.execute(
            insert(TipEntry).values(
                hotel_id=ctx.hotel_id,
                outlet_id=c.outlet_id,
                user_id=c.server_id,
                kind="earned",
                amount_minor=tip,
                currency=c.currency,
                payment_id=payment_id,
                business_date=on,
                created_by=ctx.actor_id,
            )
        )
    if amount == due:
        await _service_for_staff(s, ctx, c, payment_id, on, give=True)
        await s.execute(
            update(Check)
            .where(Check.hotel_id == ctx.hotel_id, Check.id == c.id)
            .values(status="paid", closed_at=datetime.now(UTC))
        )
    await write_audit(
        s, ctx, "check.payment", "check", c.id,
        new_value={"method": method, "amount_minor": amount, "tip_minor": tip, "closed": amount == due},
    )  # fmt: skip
    return await checks.get_check(uow, ctx, check_id)


async def reverse(
    uow: UnitOfWork, ctx: TenantContext, check_id: uuid.UUID, payment_id: uuid.UUID, reason: str
) -> dict[str, Any]:
    """A manager undoes a cash or card payment: the money leaves the same till it came into, the
    tip is taken back, and the bill is open again."""
    s = uow.session
    c = await checks.lock_check(s, ctx, check_id, is_open=False)
    if c.status == "voided":
        raise AppError("INVALID_TRANSITION", "This bill was voided.")
    rows = list(
        (
            await s.execute(
                select(CheckPayment).where(
                    CheckPayment.hotel_id == ctx.hotel_id, CheckPayment.check_id == check_id
                )
            )
        ).scalars()
    )
    p = next((x for x in rows if x.id == payment_id), None)
    if p is None:
        raise AppError("NOT_FOUND")
    if p.reverses_id is not None or any(x.reverses_id == p.id for x in rows):
        raise AppError("INVALID_TRANSITION", "This payment was already reversed.")
    if p.method == "online":
        raise AppError("INVALID_TRANSITION", "Refund an online payment under Online payments.")
    if p.method == "room_charge" or p.shift_id is None:
        raise AppError("INVALID_TRANSITION", "Correct a room charge with an adjustment on the guest's bill.")
    shift = await lock_shift(s, ctx, p.shift_id)
    if shift.status != "open":
        raise AppError("INVALID_TRANSITION", "That till is already cashed up, so its payments are final.")
    await _undo(s, ctx, c, p, reason)
    return await checks.get_check(uow, ctx, check_id)


async def _undo(s: AsyncSession, ctx: TenantContext, c: Check, p: CheckPayment, reason: str) -> None:
    settings = await checks.settings_of(s, ctx)
    on = business_date(settings.timezone)
    back = (
        await s.execute(
            insert(CheckPayment)
            .values(
                hotel_id=ctx.hotel_id,
                check_id=c.id,
                shift_id=p.shift_id,
                method=p.method,
                amount_minor=-p.amount_minor,
                tip_minor=-p.tip_minor,
                currency=p.currency,
                terminal_reference=p.terminal_reference,
                guest_payment_id=p.guest_payment_id,
                reverses_id=p.id,
                reason=reason,
                business_date=on,
                taken_by=ctx.actor_id,
            )
            .returning(CheckPayment.id)
        )
    ).scalar_one()
    if p.tip_minor:
        earned = (
            await s.execute(
                select(TipEntry).where(
                    TipEntry.hotel_id == ctx.hotel_id,
                    TipEntry.payment_id == p.id,
                    TipEntry.source == "tip",
                )
            )
        ).scalar_one()
        await s.execute(
            insert(TipEntry).values(
                hotel_id=ctx.hotel_id,
                outlet_id=earned.outlet_id,
                user_id=earned.user_id,
                kind="reversed",
                amount_minor=-p.tip_minor,
                currency=p.currency,
                payment_id=back,
                business_date=on,
                created_by=ctx.actor_id,
            )
        )
    await _service_for_staff(s, ctx, c, back, on, give=False)
    await s.execute(
        update(Check)
        .where(Check.hotel_id == ctx.hotel_id, Check.id == c.id)
        .values(status="open", closed_at=None)
    )
    await write_audit(
        s, ctx, "check.payment_reversed", "check", c.id, reason=reason,
        old_value={"method": p.method, "amount_minor": p.amount_minor, "tip_minor": p.tip_minor},
    )  # fmt: skip


# --- Paid on the guest's phone (D121) -------------------------------------------------------


async def record_online(
    uow: UnitOfWork, ctx: TenantContext, p: GuestPayment, amount: int, tip: int
) -> tuple[int, int]:
    """Puts a payment the provider confirmed on the bill, up to what is still owed. It belongs
    to no till, so it never changes a waiter's cash-up. Returns (on the bill, tip) used."""
    s = uow.session
    if p.check_id is None:
        return 0, 0
    c = await checks.lock_check(s, ctx, p.check_id, is_open=False)
    total, paid = await checks.owed(s, ctx, c.id)
    due = total - paid if c.status == "open" else 0
    applied = min(amount, max(0, due))
    if applied == 0:
        return 0, 0
    settings = await checks.settings_of(s, ctx)
    on = business_date(settings.timezone)
    payment_id = (
        await s.execute(
            insert(CheckPayment)
            .values(
                hotel_id=ctx.hotel_id,
                check_id=c.id,
                method="online",
                amount_minor=applied,
                tip_minor=tip,
                currency=c.currency,
                guest_payment_id=p.id,
                business_date=on,
            )
            .returning(CheckPayment.id)
        )
    ).scalar_one()
    if tip:
        await s.execute(
            insert(TipEntry).values(
                hotel_id=ctx.hotel_id,
                outlet_id=c.outlet_id,
                user_id=c.server_id,
                kind="earned",
                amount_minor=tip,
                currency=c.currency,
                payment_id=payment_id,
                business_date=on,
            )
        )
        # The tip they told the waiter about is paid now, so nobody adds it again.
        await s.execute(
            update(Check).where(Check.hotel_id == ctx.hotel_id, Check.id == c.id).values(tip_offer_minor=None)
        )
    if applied == due:
        await _service_for_staff(s, ctx, c, payment_id, on, give=True)
        await s.execute(
            update(Check)
            .where(Check.hotel_id == ctx.hotel_id, Check.id == c.id)
            .values(status="paid", closed_at=datetime.now(UTC))
        )
    await write_audit(
        s, ctx, "check.payment", "check", c.id,
        new_value={"method": "online", "amount_minor": applied, "tip_minor": tip, "closed": applied == due},
    )  # fmt: skip
    return applied, tip


async def undo_online(uow: UnitOfWork, ctx: TenantContext, p: GuestPayment, reason: str) -> None:
    """A refund was approved: the payment comes off the bill, which opens again."""
    s = uow.session
    if p.check_id is None:
        raise AppError("NOT_FOUND")
    c = await checks.lock_check(s, ctx, p.check_id, is_open=False)
    if c.status == "voided":
        raise AppError("INVALID_TRANSITION", "This bill was voided.")
    taken = (
        await s.execute(
            select(CheckPayment).where(
                CheckPayment.hotel_id == ctx.hotel_id,
                CheckPayment.guest_payment_id == p.id,
                CheckPayment.reverses_id.is_(None),
            )
        )
    ).scalar_one()
    await _undo(s, ctx, c, taken, reason)
