"""What a restaurant or bar sold (D117): by payment method, waiter and item, for a day or range.
Room charges are shown apart: they are paid with the guest's hotel bill."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import text

from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork
from app.services import reservations as engine
from app.services.pricing import money
from app.services.restaurant.checks import settings_of

# A bill belongs to the day it was closed, in the hotel's time.
PAID = (
    "FROM app.checks c WHERE c.hotel_id = :h AND c.outlet_id = :o AND c.status = 'paid' "
    "AND (c.closed_at AT TIME ZONE :tz)::date BETWEEN :a AND :b"
)


async def report(
    uow: UnitOfWork, ctx: TenantContext, outlet_id: uuid.UUID, start: date, end: date
) -> dict[str, Any]:
    if end < start or (end - start).days > 366:
        raise AppError("VALIDATION_FAILED", "Choose a period of at most a year.")
    s = uow.session
    await engine._outlet(s, ctx, outlet_id)
    settings = await settings_of(s, ctx)
    c = settings.currency
    args = {"h": ctx.hotel_id, "o": outlet_id, "tz": settings.timezone, "a": start, "b": end}
    head = (await s.execute(text(f"SELECT count(*), coalesce(sum(c.covers), 0) {PAID}"), args)).one()
    items = (
        await s.execute(
            text(
                "SELECT i.name, sum(i.quantity) AS quantity, sum(i.line_total_minor) AS total, "  # noqa: S608
                "sum(i.vat_minor) AS vat FROM app.check_items i WHERE i.hotel_id = :h "
                f"AND i.status <> 'voided' AND i.check_id IN (SELECT c.id {PAID}) "
                "GROUP BY i.name ORDER BY total DESC, i.name"
            ),
            args,
        )
    ).all()
    methods = (
        await s.execute(
            text(
                "SELECT p.method, sum(p.amount_minor) AS total, sum(p.tip_minor) AS tips "  # noqa: S608
                f"FROM app.check_payments p WHERE p.hotel_id = :h AND p.check_id IN (SELECT c.id {PAID}) "
                "GROUP BY p.method ORDER BY p.method"
            ),
            args,
        )
    ).all()
    servers = (
        await s.execute(
            text(
                "SELECT u.name, count(DISTINCT p.check_id) AS bills, sum(p.amount_minor) AS total, "  # noqa: S608
                "sum(p.tip_minor) AS tips FROM app.check_payments p JOIN app.checks k ON k.id = p.check_id "
                f"JOIN app.users u ON u.id = k.server_id WHERE p.hotel_id = :h "
                f"AND k.id IN (SELECT c.id {PAID}) GROUP BY u.id, u.name ORDER BY total DESC, u.name"
            ),
            args,
        )
    ).all()
    voids = (
        await s.execute(
            text(
                "SELECT count(*), coalesce(sum(i.line_total_minor), 0) FROM app.check_items i "
                "JOIN app.checks k ON k.id = i.check_id WHERE i.hotel_id = :h AND k.outlet_id = :o "
                "AND i.status = 'voided' AND i.sent_at IS NOT NULL "
                "AND (i.voided_at AT TIME ZONE :tz)::date BETWEEN :a AND :b"
            ),
            args,
        )
    ).one()
    added = (
        await s.execute(
            text(
                "SELECT coalesce(sum(round(i.line_total_minor * k.service_bp / 10000.0)), 0) "  # noqa: S608
                "FROM app.check_items i JOIN app.checks k ON k.id = i.check_id WHERE i.hotel_id = :h "
                f"AND i.status <> 'voided' AND k.id IN (SELECT c.id {PAID})"
            ),
            args,
        )
    ).scalar_one()
    total = sum(int(i.total) for i in items)
    bills, covers = int(head[0]), int(head[1])
    return {
        "start": start,
        "end": end,
        "bills": bills,
        "covers": covers,
        "sales": money(total, c),
        "vat": money(sum(int(i.vat) for i in items), c),
        "tips": money(sum(int(m.tips) for m in methods), c),
        "service": money(int(added), c),
        "average_per_cover": money(total // covers if covers else 0, c),
        "voided_items": int(voids[0]),
        "voided": money(int(voids[1]), c),
        "by_method": [
            {"method": m.method, "amount": money(int(m.total), c), "tips": money(int(m.tips), c)}
            for m in methods
        ],
        "by_server": [
            {
                "name": x.name,
                "bills": x.bills,
                "amount": money(int(x.total), c),
                "tips": money(int(x.tips), c),
            }
            for x in servers
        ],
        "items": [
            {"name": i.name, "quantity": int(i.quantity), "amount": money(int(i.total), c)} for i in items
        ],
    }
