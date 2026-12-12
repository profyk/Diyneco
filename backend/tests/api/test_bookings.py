"""The booking engine (D104): server pricing, one room never sold twice, frozen prices,
holds that expire, CPA-shaped cancellation fees, and bookings that become ordinary stays."""

from __future__ import annotations

import asyncio
from datetime import date, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services import bookings
from tests.api.test_room_service import idem

TODAY = date.today()


def d(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


def body(hotel, arrival: int = 1, departure: int = 3, **extra):
    return {
        "room_type_id": str(hotel.room_type_id),
        "arrival": d(arrival),
        "departure": d(departure),
        "adults": 2,
        "guest_name": "Lerato Dlamini",
        "guest_email": "lerato@example.com",
        **extra,
    }


async def test_a_booking_creates_a_priced_reserved_stay(client, factory, owner_engine, mailbox):
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    made = await client.post(
        "/bookings", json=body(hotel, expected_total_minor=300000), headers={**gm, **idem()}
    )
    assert made.status_code == 201, made.text
    b = made.json()
    assert b["status"] == "confirmed" and b["reference"].startswith("DY") and len(b["reference"]) == 10
    assert b["room"] == "101" and b["stay_status"] == "reserved" and b["nights"] == 2
    assert b["total"]["amount_minor"] == 300000 and b["price"]["engine"] == "stay-pricing/1"
    assert "Nothing is charged if the stay cannot go ahead" in b["policy"]["description"]
    assert any(m.to == "lerato@example.com" and b["reference"] in m.subject for m in mailbox.sent)
    stay = (await client.get(f"/stays/{b['stay_id']}", headers=gm)).json()
    assert stay["status"] == "reserved"
    cal = (await client.get(f"/availability?from={d(1)}&to={d(1)}", headers=gm)).json()
    assert cal["room_types"][0]["nights"][0]["available"] == 1

    # The next booking gets the other room; a third finds nothing.
    second = await client.post("/bookings", json=body(hotel), headers={**gm, **idem()})
    assert second.json()["room"] == "102"
    third = await client.post("/bookings", json=body(hotel), headers={**gm, **idem()})
    assert third.json()["error"]["code"] == "ROOM_NOT_AVAILABLE"

    # The agreed price can never change, even for the database owner.
    async with owner_engine.begin() as conn:
        with pytest.raises(Exception, match="cannot change"):
            await conn.execute(text("UPDATE app.bookings SET total_minor = 1 WHERE id = :b"), {"b": b["id"]})


async def test_the_price_shown_must_still_be_the_price(client, factory):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    stale = await client.post("/bookings", json=body(hotel, expected_total_minor=1), headers={**gm, **idem()})
    assert stale.json()["error"]["code"] == "PRICE_CHANGED"
    assert stale.json()["error"]["details"]["total"]["amount_minor"] == 300000
    past = await client.post("/bookings", json=body(hotel, arrival=-1, departure=1), headers={**gm, **idem()})
    assert past.json()["error"]["code"] == "VALIDATION_FAILED"
    crowded = await client.post("/bookings", json={**body(hotel), "adults": 5}, headers={**gm, **idem()})
    assert crowded.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_concurrent_bookings_never_take_the_last_room_twice(client, factory, owner_engine):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    results = await asyncio.gather(
        *[client.post("/bookings", json=body(hotel), headers={**gm, **idem()}) for _ in range(6)]
    )
    codes = sorted(r.status_code for r in results)
    assert codes.count(201) == 1, [r.text for r in results]
    assert all(r.json()["error"]["code"] == "ROOM_NOT_AVAILABLE" for r in results if r.status_code != 201)
    async with owner_engine.connect() as conn:
        n = (
            await conn.execute(
                text("SELECT count(*) FROM app.stays WHERE hotel_id = :h AND status = 'reserved'"),
                {"h": hotel.id},
            )
        ).scalar_one()
    assert n == 1


async def test_check_in_posts_each_night_at_the_agreed_price(client, factory, owner_engine):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    gm_s = await factory.step_up(hotel, "general_manager", gm)
    await client.post(
        "/rates/periods",
        json={
            "name": "Night two",
            "starts_on": d(1),
            "ends_on": d(1),
            "rate": {"amount_minor": 180000, "currency": "ZAR"},
        },
        headers=gm_s,
    )
    b = (
        await client.post("/bookings", json=body(hotel, arrival=0, departure=2), headers={**gm, **idem()})
    ).json()
    assert b["total"]["amount_minor"] == 330000
    # A later rate change does not reach this booking.
    await client.post(
        "/rates/periods",
        json={
            "name": "Later",
            "starts_on": d(0),
            "ends_on": d(5),
            "rate": {"amount_minor": 999900, "currency": "ZAR"},
            "priority": 9,
        },
        headers=gm_s,
    )
    checked = await client.post(f"/stays/{b['stay_id']}/check-in", headers={**gm, **idem()})
    assert checked.status_code == 200, checked.text
    async with owner_engine.connect() as conn:
        amounts = (
            (
                await conn.execute(
                    text(
                        "SELECT e.amount_minor FROM app.folio_entries e JOIN app.folios f ON f.id = e.folio_id "
                        "WHERE f.stay_id = :s ORDER BY e.business_date"
                    ),
                    {"s": b["stay_id"]},
                )
            )
            .scalars()
            .all()
        )
    assert amounts == [150000, 180000]
    # The booked dates are part of the agreed price.
    stay = (await client.get(f"/stays/{b['stay_id']}", headers=gm)).json()
    moved = await client.patch(
        f"/stays/{b['stay_id']}",
        json={"departure_date": d(3)},
        headers={**gm, "If-Match": f'"{stay["version"]}"'},
    )
    assert moved.json()["error"]["code"] == "INVALID_TRANSITION"


async def test_holds_expire_and_release_the_room(client, factory, worker_engine, owner_engine):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    held = (await client.post("/bookings", json=body(hotel, hold=True), headers={**gm, **idem()})).json()
    assert held["status"] == "held" and held["hold_expires_at"]
    assert (await client.post("/bookings", json=body(hotel), headers={**gm, **idem()})).json()["error"][
        "code"
    ] == ("ROOM_NOT_AVAILABLE")
    async with owner_engine.begin() as conn:
        await conn.execute(
            text("UPDATE app.bookings SET hold_expires_at = now() - interval '1 minute' WHERE id = :b"),
            {"b": held["id"]},
        )
    assert await bookings.expire_holds(async_sessionmaker(worker_engine, expire_on_commit=False)) >= 1
    after = (await client.get(f"/bookings/{held['id']}", headers=gm)).json()
    assert after["status"] == "expired" and after["stay_status"] == "cancelled"
    assert [e["action"] for e in after["events"]] == ["created", "expired"]
    late = await client.post(f"/bookings/{held['id']}/confirm", headers={**gm, **idem()})
    assert late.json()["error"]["code"] == "INVALID_TRANSITION"
    assert (await client.post("/bookings", json=body(hotel), headers={**gm, **idem()})).status_code == 201


def test_cancellation_fees_follow_the_policy_and_the_law():
    policy = {
        "tiers": [{"min_days": 14, "fee_bp": 0}, {"min_days": 3, "fee_bp": 5000}],
        "late_fee_bp": 8000,
        "no_show_fee_bp": 10000,
    }
    fee = bookings.cancellation_fee
    assert fee(policy, 100000, 20, no_show=False, reason_code="guest_request") == 0
    assert fee(policy, 100000, 5, no_show=False, reason_code="guest_request") == 50000
    assert fee(policy, 100000, 1, no_show=False, reason_code="guest_request") == 80000
    assert fee(policy, 100000, 0, no_show=True, reason_code="no_show") == 100000
    assert fee(policy, 100000, 1, no_show=False, reason_code="death_or_hospitalisation") == 0
    assert fee(policy, 100000, 1, no_show=False, reason_code="property_request") == 0


async def test_cancel_no_show_and_policies(client, factory):
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    bad = await client.post(
        "/cancellation-policies",
        json={
            "name": "Odd",
            "tiers": [{"min_days": 7, "fee_bp": 5000}, {"min_days": 2, "fee_bp": 1000}],
            "late_fee_bp": 10000,
            "no_show_fee_bp": 10000,
        },
        headers=gm,
    )
    assert bad.json()["error"]["code"] == "VALIDATION_FAILED"
    strict = await client.post(
        "/cancellation-policies",
        json={
            "name": "Strict",
            "tiers": [{"min_days": 30, "fee_bp": 0}],
            "late_fee_bp": 10000,
            "no_show_fee_bp": 10000,
            "is_default": True,
        },
        headers=gm,
    )
    assert strict.status_code == 201 and "30 days" in strict.json()["description"]
    b = (
        await client.post("/bookings", json=body(hotel, arrival=2, departure=4), headers={**gm, **idem()})
    ).json()
    assert b["policy"]["name"] == "Strict"
    no_reason = await client.post(
        f"/bookings/{b['id']}/cancel",
        json={"reason_code": "death_or_hospitalisation"},
        headers={**gm, **idem()},
    )
    assert no_reason.json()["error"]["code"] == "REASON_REQUIRED"
    excused = await client.post(
        f"/bookings/{b['id']}/cancel",
        json={"reason_code": "death_or_hospitalisation", "reason": "Hospital letter seen"},
        headers={**gm, **idem()},
    )
    assert excused.json()["status"] == "cancelled" and excused.json()["cancellation_fee"]["amount_minor"] == 0
    assert excused.json()["stay_status"] == "cancelled"

    b2 = (
        await client.post("/bookings", json=body(hotel, arrival=2, departure=4), headers={**gm, **idem()})
    ).json()
    charged = await client.post(
        f"/bookings/{b2['id']}/cancel", json={"reason_code": "guest_request"}, headers={**gm, **idem()}
    )
    assert charged.json()["cancellation_fee"]["amount_minor"] == 300000  # strict: inside 30 days, whole stay
    again = await client.post(
        f"/bookings/{b2['id']}/cancel", json={"reason_code": "guest_request"}, headers={**gm, **idem()}
    )
    assert again.json()["error"]["code"] == "INVALID_TRANSITION"

    early = (
        await client.post("/bookings", json=body(hotel, arrival=2, departure=3), headers={**gm, **idem()})
    ).json()
    assert (await client.post(f"/bookings/{early['id']}/no-show", headers={**gm, **idem()})).json()["error"][
        "code"
    ] == ("INVALID_TRANSITION")
    listed = (await client.get("/bookings?status=cancelled", headers=gm)).json()["data"]
    assert {x["id"] for x in listed} == {b["id"], b2["id"]}


async def test_bookings_belong_to_one_hotel(client, factory):
    a = await factory.hotel(rooms=1)
    b = await factory.hotel(rooms=1)
    gm_a = await factory.auth(a, "general_manager")
    gm_b = await factory.auth(b, "general_manager")
    made = (await client.post("/bookings", json=body(a), headers={**gm_a, **idem()})).json()
    assert (await client.get(f"/bookings/{made['id']}", headers=gm_b)).status_code == 404
    other = await client.post("/bookings", json=body(a), headers={**gm_b, **idem()})
    assert other.status_code == 404
    kitchen = await factory.auth(a, "kitchen_staff")
    assert (await client.get("/bookings", headers=kitchen)).json()["error"]["code"] == "PERMISSION_DENIED"
