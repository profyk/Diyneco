"""A traveller's notifications and phones (D123)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customers import Customer, CustomerSession
from app.models.traveller_push import CustomerNotification, CustomerPushDelivery, CustomerPushDevice
from app.services.traveller_push.text import words

MAX_DEVICES = 10


async def notify(
    s: AsyncSession,
    customer_id: uuid.UUID,
    kind: str,
    *,
    key: str,
    link: str,
    property_name: str = "",
    push: bool = True,
) -> bool:
    """Adds one notification, once per `key`, and queues it for each of the traveller's phones.
    `push=False` keeps it in the app only (news too old to interrupt someone with)."""
    c = (
        await s.execute(select(Customer).where(Customer.id == customer_id, Customer.status == "active"))
    ).scalar_one_or_none()
    if c is None:
        return False
    title, body = words(kind, c.language, property_name)
    new_id = (
        await s.execute(
            pg_insert(CustomerNotification)
            .values(customer_id=c.id, kind=kind, title=title, body=body, link=link, dedupe_key=key)
            .on_conflict_do_nothing(index_elements=["customer_id", "dedupe_key"])
            .returning(CustomerNotification.id)
        )
    ).scalar_one_or_none()
    if new_id is None:
        return False
    if push and c.notify_push:
        phones = (await s.execute(_live_devices(c.id))).scalars().all()
        for device_id in phones:
            await s.execute(insert(CustomerPushDelivery).values(notification_id=new_id, device_id=device_id))
    return True


def _live_devices(customer_id: uuid.UUID) -> Any:
    """Phones whose sign-in is still open: signing out anywhere stops its notifications."""
    signed_in = select(CustomerSession.id).where(
        CustomerSession.family_id == CustomerPushDevice.family_id,
        CustomerSession.customer_id == customer_id,
        CustomerSession.revoked_at.is_(None),
        CustomerSession.expires_at > func.now(),
    )
    return select(CustomerPushDevice.id).where(
        CustomerPushDevice.customer_id == customer_id,
        CustomerPushDevice.disabled_at.is_(None),
        signed_in.exists(),
    )


async def register_device(
    s: AsyncSession, customer_id: uuid.UUID, session_id: uuid.UUID, token: str, platform: str
) -> None:
    """A phone belongs to whoever signed in on it last."""
    family = (
        await s.execute(select(CustomerSession.family_id).where(CustomerSession.id == session_id))
    ).scalar_one()
    before = (
        await s.execute(select(CustomerPushDevice.customer_id).where(CustomerPushDevice.token == token))
    ).scalar_one_or_none()
    if before is not None and before != customer_id:
        await s.execute(delete(CustomerPushDevice).where(CustomerPushDevice.token == token))
    values = {"customer_id": customer_id, "family_id": family, "platform": platform, "disabled_at": None}
    await s.execute(
        pg_insert(CustomerPushDevice)
        .values(token=token, **values)
        .on_conflict_do_update(index_elements=[CustomerPushDevice.token], set_=values)
    )
    keep = (
        select(CustomerPushDevice.id)
        .where(CustomerPushDevice.customer_id == customer_id)
        .order_by(CustomerPushDevice.updated_at.desc())
        .limit(MAX_DEVICES)
    )
    await s.execute(
        delete(CustomerPushDevice).where(
            CustomerPushDevice.customer_id == customer_id, CustomerPushDevice.id.not_in(keep)
        )
    )


async def remove_device(s: AsyncSession, customer_id: uuid.UUID, token: str) -> None:
    await s.execute(
        delete(CustomerPushDevice).where(
            CustomerPushDevice.customer_id == customer_id, CustomerPushDevice.token == token
        )
    )


async def newest(s: AsyncSession, customer_id: uuid.UUID) -> dict[str, Any]:
    mine = CustomerNotification.customer_id == customer_id
    rows = (
        await s.execute(
            select(CustomerNotification)
            .where(mine)
            .order_by(CustomerNotification.created_at.desc())
            .limit(50)
        )
    ).scalars()
    unread = (
        await s.execute(
            select(func.count())
            .select_from(CustomerNotification)
            .where(mine, CustomerNotification.read_at.is_(None))
        )
    ).scalar_one()
    keys = ("id", "kind", "title", "body", "link", "created_at", "read_at")
    return {"data": [{k: getattr(n, k) for k in keys} for n in rows], "unread": unread}


async def mark_read(s: AsyncSession, customer_id: uuid.UUID) -> None:
    await s.execute(
        update(CustomerNotification)
        .where(CustomerNotification.customer_id == customer_id, CustomerNotification.read_at.is_(None))
        .values(read_at=datetime.now(UTC))
    )
