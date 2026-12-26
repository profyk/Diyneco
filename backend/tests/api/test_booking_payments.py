"""Online payment of marketplace bookings through the sandbox (D111): confirmation only from the
server-side settlement, refunds on cancellation, late payments refunded, never oversold."""

from __future__ import annotations

from datetime import date, timedelta
from types import SimpleNamespace

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services import booking_payments, bookings
from tests.api.test_care import traveller
from tests.api.test_marketplace import live_property
from tests.api.test_room_service import idem

TODAY = date.today()


def d(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


async def _online(client, me, slug: str, arrival: int, departure: int):
    page = (
        await client.get(
            f"/marketplace/properties/{slug}?arrival={d(arrival)}&departure={d(departure)}&adults=2"
        )
    ).json()
    room = page["room_types"][0]
    return await client.post(
        "/customer/bookings",
        json={
            "slug": slug,
            "room_type_id": room["id"],
            "arrival": d(arrival),
            "departure": d(departure),
            "adults": 2,
            "expected_total_minor": room["quote"]["total"]["amount_minor"],
            "accept_policy": True,
            "payment": "online",
        },
        headers={**me, **idem()},
    )


def test_online_payment_is_off_in_production():
    assert (
        booking_payments.sandbox_allowed(SimpleNamespace(settings=SimpleNamespace(app_env="production")))
        is False
    )
    assert (
        booking_payments.sandbox_allowed(SimpleNamespace(settings=SimpleNamespace(app_env="staging"))) is True
    )


async def test_pay_online_confirm_and_refund_on_cancel(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"payer.{slug[-6:]}@example.com")
    r = await _online(client, me, slug, 20, 22)
    assert r.status_code == 201, r.text
    b = r.json()
    assert b["status"] == "held" and b["checkout_url"] and b["test_mode"] is True
    failed = await client.post(
        f"/customer/bookings/{b['reference']}/sandbox", json={"outcome": "failed"}, headers=me
    )
    assert failed.json()["payment_result"] == "failed" and failed.json()["status"] == "held"
    # A failed attempt leaves nothing pending to settle.
    again = await client.post(
        f"/customer/bookings/{b['reference']}/sandbox", json={"outcome": "succeeded"}, headers=me
    )
    assert again.json()["error"]["code"] == "INVALID_TRANSITION"


async def test_successful_payment_confirms_and_cancellation_refunds(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"payok.{slug[-6:]}@example.com")
    b = (await _online(client, me, slug, 20, 22)).json()
    paid = await client.post(
        f"/customer/bookings/{b['reference']}/sandbox", json={"outcome": "succeeded"}, headers=me
    )
    assert paid.status_code == 200, paid.text
    assert paid.json()["payment_result"] == "confirmed" and paid.json()["status"] == "confirmed"
    assert paid.json()["paid"]["amount_minor"] == 300000
    # Standard policy: free cancellation more than 7 days ahead, so everything comes back.
    cancelled = await client.post(f"/customer/bookings/{b['reference']}/cancel", headers=me)
    assert (
        cancelled.json()["status"] == "cancelled" and cancelled.json()["refunded"]["amount_minor"] == 300000
    )
    staff = next(
        x
        for x in (await client.get("/bookings?status=cancelled", headers=gm)).json()["data"]
        if x["reference"] == b["reference"]
    )
    assert staff["paid"]["amount_minor"] == 300000 and staff["refunded"]["amount_minor"] == 300000
    async with owner_engine.begin() as conn:
        rows = (
            await conn.execute(
                text("SELECT kind, reason FROM app.booking_money WHERE booking_id = :b ORDER BY created_at"),
                {"b": staff["id"]},
            )
        ).all()
    assert [tuple(r) for r in rows] == [("payment", "booking"), ("refund", "cancellation")]


async def test_a_payment_after_the_hold_ran_out_is_refunded_not_oversold(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"late.{slug[-6:]}@example.com")
    b = (await _online(client, me, slug, 25, 27)).json()
    async with owner_engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE app.bookings SET hold_expires_at = now() - interval '1 minute' WHERE reference = :r"
            ),
            {"r": b["reference"]},
        )
    await bookings.expire_holds(async_sessionmaker(worker_engine, expire_on_commit=False))
    late = await client.post(
        f"/customer/bookings/{b['reference']}/sandbox", json={"outcome": "succeeded"}, headers=me
    )
    out = late.json()
    assert out["payment_result"] == "late_refunded" and out["status"] == "expired"
    assert out["paid"]["amount_minor"] == out["refunded"]["amount_minor"] == 300000
