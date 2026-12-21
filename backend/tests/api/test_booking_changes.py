"""Moving a booking to new dates (D112): priced on the server, never oversold, the old price
kept as evidence, no way round the cancellation fee; and the PDF confirmation."""

from __future__ import annotations

import asyncio

import pytest
from sqlalchemy import text

from tests.api.test_booking_payments import _online
from tests.api.test_bookings import body, d
from tests.api.test_care import traveller
from tests.api.test_marketplace import live_property
from tests.api.test_room_service import idem


async def _book(client, gm, hotel, arrival=1, departure=3, **extra):
    r = await client.post(
        "/bookings", json=body(hotel, arrival, departure, **extra), headers={**gm, **idem()}
    )
    assert r.status_code == 201, r.text
    return r.json()


def _change(client, who, url, arrival, departure, total):
    return client.post(
        f"{url}/change-dates",
        json={"arrival": d(arrival), "departure": d(departure), "expected_total_minor": total},
        headers={**who, **idem()},
    )


async def test_new_dates_are_quoted_agreed_and_the_old_price_is_kept(client, factory, owner_engine, mailbox):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    b = await _book(client, gm, hotel)
    url = f"/bookings/{b['id']}"
    # Overlapping its own nights in the only room is fine: a booking does not block itself.
    q = await client.post(f"{url}/change-quote", json={"arrival": d(2), "departure": d(5)}, headers=gm)
    assert q.status_code == 200, q.text
    assert q.json()["new_total"]["amount_minor"] == 450000
    assert q.json()["difference"]["amount_minor"] == 150000
    assert (await client.get(url, headers=gm)).json()["arrival_date"] == d(1)  # nothing changed yet

    stale = await _change(client, gm, url, 2, 5, 300000)
    assert stale.json()["error"]["code"] == "PRICE_CHANGED"
    same = await _change(client, gm, url, 1, 3, 300000)
    assert same.json()["error"]["code"] == "VALIDATION_FAILED"
    past = await _change(client, gm, url, -1, 3, 600000)
    assert past.json()["error"]["code"] == "VALIDATION_FAILED"

    moved = await _change(client, gm, url, 2, 5, 450000)
    assert moved.status_code == 200, moved.text
    m = moved.json()
    assert (m["arrival_date"], m["departure_date"], m["nights"]) == (d(2), d(5), 3)
    assert m["total"]["amount_minor"] == 450000 and len(m["price"]["nights"]) == 3
    assert m["reference"] == b["reference"] and m["policy"] == b["policy"]
    stay = (await client.get(f"/stays/{b['stay_id']}", headers=gm)).json()
    assert (stay["arrival_date"], stay["departure_date"]) == (d(2), d(5))
    assert any("changed" in x.subject and b["reference"] in x.subject for x in mailbox.sent)

    async with owner_engine.begin() as conn:
        await conn.execute(text("SELECT set_config('app.hotel_id', :h, true)"), {"h": str(hotel.id)})
        rows = (
            await conn.execute(
                text("SELECT old_total_minor, new_total_minor, old_price_snapshot FROM app.booking_revisions")
            )
        ).all()
        assert [(r[0], r[1]) for r in rows] == [(300000, 450000)] and len(rows[0][2]["nights"]) == 2
    # Without its own revision row the price is still frozen, and revisions cannot be rewritten.
    for sql in (
        "UPDATE app.bookings SET total_minor = 1",
        "UPDATE app.booking_revisions SET new_total_minor = 1",
    ):
        with pytest.raises(Exception, match=r"cannot change|append-only|not allowed|immutable"):
            async with owner_engine.begin() as conn:
                await conn.execute(text("SELECT set_config('app.hotel_id', :h, true)"), {"h": str(hotel.id)})
                await conn.execute(text(sql))


async def test_a_change_cannot_take_a_room_someone_else_has(client, factory):
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    first = await _book(client, gm, hotel, 1, 3)
    other = await _book(client, gm, hotel, 5, 7)
    assert first["room"] == other["room"] == "101"
    moved = await _change(client, gm, f"/bookings/{first['id']}", 5, 7, 300000)
    assert moved.json()["room"] == "102"  # its own room is taken then, so it gets the free one
    third = await _book(client, gm, hotel, 1, 3)
    full = await _change(client, gm, f"/bookings/{third['id']}", 6, 8, 300000)
    assert full.json()["error"]["code"] == "ROOM_NOT_AVAILABLE"


async def test_simultaneous_changes_and_bookings_never_oversell(client, factory):
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    a = await _book(client, gm, hotel, 1, 3)
    b = await _book(client, gm, hotel, 1, 3)
    await _book(client, gm, hotel, 10, 12)  # one room left on nights 10 and 11
    results = await asyncio.gather(
        _change(client, gm, f"/bookings/{a['id']}", 10, 12, 300000),
        _change(client, gm, f"/bookings/{b['id']}", 10, 12, 300000),
        client.post("/bookings", json=body(hotel, 10, 12), headers={**gm, **idem()}),
    )
    won = [r for r in results if r.status_code in (200, 201)]
    assert len(won) == 1, [r.text for r in results]
    assert all(r.json()["error"]["code"] == "ROOM_NOT_AVAILABLE" for r in results if r not in won)


async def test_other_hotels_and_finished_bookings_are_refused(client, factory):
    hotel, stranger = await factory.hotel(rooms=1), await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    them = await factory.auth(stranger, "general_manager")
    b = await _book(client, gm, hotel)
    url = f"/bookings/{b['id']}"
    dates = {"arrival": d(4), "departure": d(6)}
    assert (await client.post(f"{url}/change-quote", json=dates, headers=them)).status_code == 404
    assert (await _change(client, them, url, 4, 6, 300000)).status_code == 404
    assert (await client.get(f"{url}/confirmation.pdf", headers=them)).status_code == 404
    await client.post(f"{url}/cancel", json={"reason_code": "guest_request"}, headers={**gm, **idem()})
    gone = await _change(client, gm, url, 4, 6, 300000)
    assert gone.json()["error"]["code"] == "INVALID_TRANSITION"
    assert (await client.get(f"{url}/confirmation.pdf", headers=gm)).status_code == 409


async def test_a_traveller_changes_only_while_cancelling_is_free(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"mover.{slug[-6:]}@example.com")
    other = await traveller(client, mailbox, f"nosy.{slug[-6:]}@example.com")

    async def book(arrival, departure):
        page = (
            await client.get(
                f"/marketplace/properties/{slug}?arrival={d(arrival)}&departure={d(departure)}&adults=2"
            )
        ).json()
        room = page["room_types"][0]
        r = await client.post(
            "/customer/bookings",
            json={
                "slug": slug,
                "room_type_id": room["id"],
                "arrival": d(arrival),
                "departure": d(departure),
                "adults": 2,
                "expected_total_minor": room["quote"]["total"]["amount_minor"],
                "accept_policy": True,
            },
            headers={**me, **idem()},
        )
        assert r.status_code == 201, r.text
        return f"/customer/bookings/{r.json()['reference']}"

    early, late = await book(20, 22), await book(2, 4)
    dates = {"arrival": d(30), "departure": d(31)}
    quote = await client.post(f"{early}/change-quote", json=dates, headers=me)
    assert quote.status_code == 200, quote.text
    total = quote.json()["new_total"]["amount_minor"]
    assert (await client.post(f"{early}/change-quote", json=dates, headers=other)).status_code == 404
    assert (await _change(client, other, early, 30, 31, total)).status_code == 404
    assert (await client.get(f"{early}/confirmation.pdf", headers=other)).status_code == 404
    moved = await _change(client, me, early, 30, 31, total)
    assert moved.status_code == 200, moved.text
    assert moved.json()["arrival_date"] == d(30) and moved.json()["nights"] == 1
    # Two days before arrival the fee applies, so moving the stay cannot be used to dodge it.
    dodge = await _change(client, me, late, 30, 31, total)
    assert dodge.json()["error"]["code"] == "INVALID_TRANSITION"
    pdf = await client.get(f"{early}/confirmation.pdf", headers=me)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-type"] == "application/pdf" and "no-store" in pdf.headers["cache-control"]


async def test_a_booking_paid_online_refunds_a_cheaper_stay_and_refuses_a_dearer_one(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"paid.{slug[-6:]}@example.com")
    b = (await _online(client, me, slug, 20, 22)).json()
    url = f"/customer/bookings/{b['reference']}"
    paid = (await client.post(f"{url}/sandbox", json={"outcome": "succeeded"}, headers=me)).json()
    assert paid["status"] == "confirmed", paid
    dearer = await client.post(f"{url}/change-quote", json={"arrival": d(20), "departure": d(24)}, headers=me)
    assert dearer.json()["error"]["code"] == "INVALID_TRANSITION"
    q = (
        await client.post(f"{url}/change-quote", json={"arrival": d(20), "departure": d(21)}, headers=me)
    ).json()
    moved = await _change(client, me, url, 20, 21, q["new_total"]["amount_minor"])
    assert moved.status_code == 200, moved.text
    m = moved.json()
    assert m["refunded"]["amount_minor"] == -q["difference"]["amount_minor"] > 0
    assert m["paid"]["amount_minor"] - m["refunded"]["amount_minor"] == m["total"]["amount_minor"]
    assert (await client.get(f"{url}/confirmation.pdf", headers=me)).content.startswith(b"%PDF")
