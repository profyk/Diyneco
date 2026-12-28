"""Sends queued notifications through Expo's push service, which passes them to Apple and Google
(https://docs.expo.dev/push-notifications/sending-notifications/).

A batch is claimed and committed before it is sent, so two workers never send the same one and a
crash means one late repeat at worst. A quarter of an hour later the receipts say whether each
arrived; a phone that removed the app is dropped."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.traveller_push import CustomerNotification, CustomerPushDelivery, CustomerPushDevice

log = logging.getLogger("diyneco.push")

SEND_URL = "https://exp.host/--/api/v2/push/send"
RECEIPTS_URL = "https://exp.host/--/api/v2/push/getReceipts"
BATCH = 100
MAX_ATTEMPTS = 5
RETRY_AFTER = timedelta(minutes=2)
RECEIPT_AFTER = timedelta(minutes=15)
GONE = "DeviceNotRegistered"
KEEP = timedelta(days=90)


async def _claim(s: AsyncSession, status: str, now: datetime, again: timedelta) -> list[Any]:
    rows = (
        await s.execute(
            select(CustomerPushDelivery, CustomerPushDevice.token, CustomerNotification)
            .join(CustomerPushDevice, CustomerPushDevice.id == CustomerPushDelivery.device_id)
            .join(CustomerNotification, CustomerNotification.id == CustomerPushDelivery.notification_id)
            .where(CustomerPushDelivery.status == status, CustomerPushDelivery.next_try_at <= now)
            .order_by(CustomerPushDelivery.next_try_at)
            .limit(BATCH)
            .with_for_update(of=CustomerPushDelivery, skip_locked=True)
        )
    ).all()
    if rows:
        await s.execute(
            update(CustomerPushDelivery)
            .where(CustomerPushDelivery.id.in_([r[0].id for r in rows]))
            .values(attempts=CustomerPushDelivery.attempts + 1, next_try_at=now + again)
        )
    return list(rows)


async def _mark(s: AsyncSession, delivery_id: uuid.UUID, **values: Any) -> None:
    await s.execute(
        update(CustomerPushDelivery).where(CustomerPushDelivery.id == delivery_id).values(**values)
    )


async def _refused(s: AsyncSession, d: CustomerPushDelivery, answer: dict[str, Any], now: datetime) -> None:
    problem = str((answer.get("details") or {}).get("error") or "refused")[:200]
    await _mark(s, d.id, status="failed", problem=problem)
    if problem == GONE:
        await s.execute(
            update(CustomerPushDevice).where(CustomerPushDevice.id == d.device_id).values(disabled_at=now)
        )


async def _post(http: httpx.AsyncClient, url: str, body: Any, token: str | None) -> Any | None:
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        res = await http.post(url, json=body, headers=headers, timeout=15.0)
        if res.status_code == 200:
            return res.json().get("data")
        log.warning("push service refused", extra={"status": res.status_code})
    except (httpx.HTTPError, ValueError) as exc:
        log.warning("push service unreachable", extra={"error": type(exc).__name__})
    return None


async def send_due(
    sm: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    token: str | None,
    now: datetime | None = None,
) -> int:
    now = now or datetime.now(UTC)
    async with sm() as s, s.begin():
        rows = await _claim(s, "pending", now, RETRY_AFTER)
    if not rows:
        return 0
    messages = [
        {
            "to": to,
            "title": n.title,
            "body": n.body,
            "sound": "default",
            "channelId": "updates",
            "priority": "high",
            "data": {"link": n.link, "id": str(n.id)},
        }
        for _, to, n in rows
    ]
    answers = await _post(http, SEND_URL, messages, token)
    sent = 0
    async with sm() as s, s.begin():
        for i, (d, _to, _n) in enumerate(rows):
            answer = answers[i] if isinstance(answers, list) and i < len(answers) else None
            if answer is None:
                if d.attempts + 1 >= MAX_ATTEMPTS:
                    await _mark(s, d.id, status="failed", problem="no answer")
            elif answer.get("status") == "ok":
                await _mark(
                    s, d.id, status="sent", ticket=str(answer.get("id")), next_try_at=now + RECEIPT_AFTER
                )
                sent += 1
            else:
                await _refused(s, d, answer, now)
    return sent


async def read_receipts(
    sm: async_sessionmaker[AsyncSession],
    http: httpx.AsyncClient,
    token: str | None,
    now: datetime | None = None,
) -> int:
    now = now or datetime.now(UTC)
    async with sm() as s, s.begin():
        rows = await _claim(s, "sent", now, RECEIPT_AFTER)
    if not rows:
        return 0
    receipts = await _post(http, RECEIPTS_URL, {"ids": [r[0].ticket for r in rows]}, token)
    async with sm() as s, s.begin():
        for d, _to, _n in rows:
            receipt = receipts.get(d.ticket) if isinstance(receipts, dict) else None
            if receipt is None:
                if d.created_at < now - timedelta(days=1):  # Expo keeps receipts for a day
                    await _mark(s, d.id, status="failed", problem="no receipt")
            elif receipt.get("status") == "ok":
                await _mark(s, d.id, status="delivered")
            else:
                await _refused(s, d, receipt, now)
    return len(rows)


async def run(sm: async_sessionmaker[AsyncSession], http: httpx.AsyncClient, token: str | None) -> None:
    await send_due(sm, http, token)
    await read_receipts(sm, http, token)


async def purge(sm: async_sessionmaker[AsyncSession], now: datetime | None = None) -> None:
    """Notifications are kept for 90 days (POPIA: no longer than useful)."""
    async with sm() as s, s.begin():
        await s.execute(
            delete(CustomerNotification).where(
                CustomerNotification.created_at < (now or datetime.now(UTC)) - KEEP
            )
        )
