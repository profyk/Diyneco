"""A provider's signed notice that something changed (D121).

It only says "look again": the payment or refund it names is asked about at the provider, so a
forged, repeated or out-of-order notice can never settle anything. Notices are optional; the
worker finds out by itself within a minute.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select, text

from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.online_payments import GuestPayment, GuestRefund
from app.models.rates import BookingPaymentAttempt
from app.services import booking_payments
from app.services.online_payments import connections, refunds, settle
from app.services.online_payments.connections import Deps


async def receive(
    st: Deps, uow: UnitOfWork, connection_id: uuid.UUID, headers: dict[str, str], body: bytes
) -> dict[str, str]:
    s = uow.session
    hotel_id = (
        await s.execute(text("SELECT app.payment_connection_hotel(:c)"), {"c": connection_id})
    ).scalar_one()
    if hotel_id is None:
        raise AppError("NOT_FOUND")
    await set_tenant(s, hotel_id)
    ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="payment notice")
    c = await connections.by_id(s, ctx, connection_id)
    (await connections.provider_for(st, c)).verify_webhook(headers, body)
    # Which of this account's open items does it name? Their ids are long and unique, so there is
    # no need to depend on where in the notice the provider puts them.
    content = body.decode("utf-8", "replace")
    seen = 0
    payments = await s.execute(
        select(GuestPayment).where(
            GuestPayment.hotel_id == hotel_id,
            GuestPayment.connection_id == c.id,
            GuestPayment.status == "pending",
        )
    )
    for p in payments.scalars().all():
        if p.provider_ref and p.provider_ref in content:
            await settle.refresh(st, uow, ctx, p)
            seen += 1
    attempts = await s.execute(
        select(BookingPaymentAttempt.id, BookingPaymentAttempt.provider_ref).where(
            BookingPaymentAttempt.hotel_id == hotel_id,
            BookingPaymentAttempt.connection_id == c.id,
            BookingPaymentAttempt.status == "pending",
        )
    )
    for attempt_id, ref in attempts.all():
        if ref and ref in content:
            await booking_payments.refresh(st, uow, ctx, attempt_id)
            seen += 1
    sent = await s.execute(
        select(GuestRefund.id, GuestRefund.provider_ref).where(
            GuestRefund.hotel_id == hotel_id,
            GuestRefund.connection_id == c.id,
            GuestRefund.status == "sent",
        )
    )
    for refund_id, ref in sent.all():
        if ref and ref in content:
            await refunds.advance(st, uow, ctx, refund_id)
            seen += 1
    return {"status": "checked" if seen else "ignored"}
