"""The reservation engine for tables, venues and spas (R1, D115): never two parties on one table
at once (even concurrently, even bypassing the code), holds that lapse, the visit lifecycle,
blocks, moves, time zones, tenancy, permissions and the traveller's flow."""

from __future__ import annotations

import asyncio
from datetime import UTC, date, datetime, time, timedelta

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.services import reservations
from tests.api.test_care import traveller
from tests.api.test_marketplace import live_property
from tests.api.test_room_service import idem

ALL_WEEK = [{"weekday": d, "opens": "12:00", "closes": "23:00"} for d in range(7)]


def day(n: int) -> str:
    return (date.today() + timedelta(days=n)).isoformat()


async def restaurant(client, gm, *, tables=((2, "T1"), (4, "T2")), **rules) -> dict:
    o = await client.post(
        "/outlets",
        json={"kind": "restaurant", "name": "The Courtyard", "hours": ALL_WEEK, "published": True, **rules},
        headers=gm,
    )
    assert o.status_code == 201, o.text
    outlet = o.json()
    for seats, label in tables:
        t = await client.post(
            f"/outlets/{outlet['id']}/resources",
            json={"label": label, "max_capacity": seats, "zone": "Terrace", "features": ["window"]},
            headers=gm,
        )
        assert t.status_code == 201, t.text
    return (await client.get(f"/outlets/{outlet['id']}", headers=gm)).json()


def booking(outlet, *, at="19:00", on=2, party=2, **extra) -> dict:
    return {
        "outlet_id": outlet["id"],
        "date": day(on),
        "time": at,
        "party_size": party,
        "guest_name": "Ayanda Zulu",
        "guest_email": "ayanda@example.com",
        **extra,
    }


async def reserve(client, gm, outlet, **kw):
    return await client.post("/reservations", json=booking(outlet, **kw), headers={**gm, **idem()})


async def test_the_smallest_free_table_is_taken_and_never_twice(client, factory, mailbox):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm)
    first = await reserve(client, gm, o)
    assert first.status_code == 201, first.text
    r = first.json()
    assert r["status"] == "confirmed" and r["reference"].startswith("DT") and r["local_time"] == "19:00"
    assert [x["label"] for x in r["resources"]] == ["T1"]
    assert any(m.to == "ayanda@example.com" and r["reference"] in m.subject for m in mailbox.sent)
    # The two-seater is taken; the next couple gets the four-seater, the third nothing.
    assert [x["label"] for x in (await reserve(client, gm, o)).json()["resources"]] == ["T2"]
    third = await reserve(client, gm, o)
    assert third.json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    # Later the same evening, after duration and turnover, T1 is free again.
    later = await reserve(client, gm, o, at="21:00")
    assert [x["label"] for x in later.json()["resources"]] == ["T1"]
    # Asking for a taken table by id is refused too.
    t1 = next(x["id"] for x in o["resources"] if x["label"] == "T1")
    taken = await reserve(client, gm, o, resource_ids=[t1])
    assert taken.json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    slots = (await client.get(f"/outlets/{o['id']}/availability?date={day(2)}&party=2", headers=gm)).json()
    seven = next(s for s in slots["slots"] if s["time"] == "19:00")
    assert seven["available"] is False and seven["resources"] == []


async def test_simultaneous_requests_for_the_last_table_give_exactly_one(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "Only"),))
    results = await asyncio.gather(*[reserve(client, gm, o) for _ in range(6)])
    assert sorted(x.status_code for x in results).count(201) == 1, [x.text for x in results]
    assert all(x.json()["error"]["code"] == "SLOT_NOT_AVAILABLE" for x in results if x.status_code != 201)


async def test_the_database_itself_refuses_an_overlap(client, factory, owner_engine):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "T1"),))
    r = (await reserve(client, gm, o)).json()
    starts = datetime.fromisoformat(r["starts_at"])
    with pytest.raises(Exception, match="already booked"):
        async with owner_engine.begin() as conn:
            await conn.execute(text("SELECT set_config('app.hotel_id', :h, true)"), {"h": str(hotel.id)})
            await conn.execute(
                text(
                    "INSERT INTO app.resource_bookings (hotel_id, resource_id, kind, reason, starts_at, ends_at) "
                    "VALUES (:h, :r, 'block', 'sneaky', :s, :e)"
                ),
                {
                    "h": hotel.id,
                    "r": r["resources"][0]["id"],
                    "s": starts + timedelta(minutes=30),
                    "e": starts + timedelta(hours=1),
                },
            )


async def test_a_lapsed_hold_frees_the_table_at_once_and_is_tidied_later(
    client, factory, owner_engine, worker_engine, app_state
):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "T1"),))
    # A hold is what a deposit checkout takes (R2); made here through the service.
    body = {**booking(o), "date": date.today() + timedelta(days=2), "time": time(19, 0), "hold": True}
    async with factory.sessionmaker() as s, s.begin():
        await set_tenant(s, hotel.id)
        ctx = TenantContext(hotel_id=hotel.id, actor_type="system", actor_id=None, actor_label="test")
        uow = UnitOfWork(session=s, sessionmaker=factory.sessionmaker)
        held = await reservations.create(app_state, uow, ctx, body, channel="direct", actor_kind="system")
    maker = async_sessionmaker(worker_engine, expire_on_commit=False)
    assert held["status"] == "held"
    assert (await reserve(client, gm, o)).json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    async with owner_engine.begin() as conn:
        await conn.execute(
            text("UPDATE app.reservations SET hold_expires_at = now() - interval '1 minute' WHERE id = :r"),
            {"r": held["id"]},
        )
    # Before the worker runs, the lapsed hold no longer blocks anyone.
    assert (await reserve(client, gm, o)).status_code == 201
    assert await reservations.expire_holds(maker) >= 1
    gone = (await client.get(f"/reservations/{held['id']}", headers=gm)).json()
    assert gone["status"] == "expired" and [e["action"] for e in gone["events"]] == ["created", "expired"]


async def test_the_visit_from_arrival_to_leaving_frees_the_table(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "T1"),))
    tomorrow = (await reserve(client, gm, o, on=1)).json()
    early = await client.post(f"/reservations/{tomorrow['id']}/no-show", json={}, headers={**gm, **idem()})
    assert early.json()["error"]["code"] == "INVALID_TRANSITION"
    r = (await reserve(client, gm, o, on=0, at="12:00")).json()
    url = f"/reservations/{r['id']}"
    for step, status in (("arrive", "arrived"), ("seat", "seated"), ("complete", "completed")):
        moved = await client.post(f"{url}/{step}", json={}, headers={**gm, **idem()})
        assert moved.status_code == 200 and moved.json()["status"] == status, moved.text
    again = await client.post(f"{url}/seat", json={}, headers={**gm, **idem()})
    assert again.json()["error"]["code"] == "INVALID_TRANSITION"
    # Cancelling needs a reason for the guest, and frees the table.
    other = (await reserve(client, gm, o, on=3)).json()
    bare = await client.post(f"/reservations/{other['id']}/cancel", json={}, headers={**gm, **idem()})
    assert bare.json()["error"]["code"] == "REASON_REQUIRED"
    done = await client.post(
        f"/reservations/{other['id']}/cancel",
        json={"reason": "Kitchen closed for repairs"},
        headers={**gm, **idem()},
    )
    assert done.json()["status"] == "cancelled"
    assert (await reserve(client, gm, o, on=3)).status_code == 201


async def test_blocks_moves_and_joined_tables(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "T1"), (2, "T2"), (4, "T3")))
    ids = {x["label"]: x["id"] for x in o["resources"]}
    r = (await reserve(client, gm, o)).json()
    assert [x["label"] for x in r["resources"]] == ["T1"]
    # A block over a reservation is refused; one at a free time works, and then holds.
    over = await client.post(
        f"/outlets/{o['id']}/resources/{ids['T1']}/blocks",
        json={"date": day(2), "starts": "18:00", "ends": "22:00", "reason": "Repairs"},
        headers=gm,
    )
    assert over.json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    blk = await client.post(
        f"/outlets/{o['id']}/resources/{ids['T2']}/blocks",
        json={"date": day(2), "starts": "18:00", "ends": "22:00", "reason": "Private event"},
        headers=gm,
    )
    assert blk.status_code == 201, blk.text
    onto_block = await client.post(
        f"/reservations/{r['id']}/move", json={"resource_ids": [ids["T2"]]}, headers={**gm, **idem()}
    )
    assert onto_block.json()["error"]["code"] == "SLOT_NOT_AVAILABLE", onto_block.text
    moved = await client.post(
        f"/reservations/{r['id']}/move", json={"resource_ids": [ids["T3"]]}, headers={**gm, **idem()}
    )
    assert [x["label"] for x in moved.json()["resources"]] == ["T3"]
    assert (await client.delete(f"/resource-blocks/{blk.json()['id']}", headers=gm)).status_code == 204
    # A party of four on two joined two-seaters.
    big = await reserve(client, gm, o, party=4, resource_ids=[ids["T1"], ids["T2"]])
    assert big.status_code == 201 and sorted(x["label"] for x in big.json()["resources"]) == ["T1", "T2"]
    too_small = await reserve(client, gm, o, party=5, resource_ids=[ids["T3"]], at="13:00")
    assert too_small.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_times_follow_the_property_time_zone(client, factory, owner_engine):
    hotel = await factory.hotel()
    async with owner_engine.begin() as conn:
        await conn.execute(
            text("UPDATE app.hotel_settings SET timezone = 'Europe/London' WHERE hotel_id = :h"),
            {"h": hotel.id},
        )
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm)
    summer = date(date.today().year + 1, 7, 15)
    winter = date(date.today().year + 1, 1, 15)
    for d, utc_hour in ((summer, 18), (winter, 19)):
        r = await client.post(
            "/reservations",
            json={**booking(o), "date": d.isoformat()},
            headers={**gm, **idem()},
        )
        body = r.json()
        assert (
            body["local_time"] == "19:00"
            and datetime.fromisoformat(body["starts_at"]).astimezone(UTC).hour == utc_hour
        )


async def test_other_hotels_and_other_roles_are_kept_out(client, factory):
    hotel, other = await factory.hotel(), await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    them = await factory.auth(other, "general_manager")
    cook = await factory.auth(hotel, "kitchen_staff")
    rec = await factory.auth(hotel, "receptionist")
    o = await restaurant(client, gm)
    r = (await reserve(client, gm, o)).json()
    assert (await client.get(f"/outlets/{o['id']}", headers=them)).status_code == 404
    assert (await client.get(f"/reservations/{r['id']}", headers=them)).status_code == 404
    assert (
        await client.post(f"/reservations/{r['id']}/seat", json={}, headers={**them, **idem()})
    ).status_code == 404
    assert (await reserve(client, them, o)).status_code == 404
    assert (await client.get("/reservations", headers=cook)).json()["error"]["code"] == "PERMISSION_DENIED"
    # The desk takes bookings but does not set up the restaurant.
    assert (await reserve(client, rec, o, at="13:00")).status_code == 201
    setup = await client.post(
        f"/outlets/{o['id']}/resources", json={"label": "T9", "max_capacity": 2}, headers=rec
    )
    assert setup.json()["error"]["code"] == "PERMISSION_DENIED"


async def test_a_traveller_reserves_a_chosen_table_and_sees_only_their_own(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    o = await restaurant(client, gm, guest_selects_resource=True, max_party=6)
    me = await traveller(client, mailbox, f"diner.{slug[-6:]}@example.com")
    nosy = await traveller(client, mailbox, f"nosy.diner.{slug[-6:]}@example.com")
    listed = (await client.get(f"/marketplace/properties/{slug}/outlets")).json()["data"]
    assert [x["name"] for x in listed] == ["The Courtyard"] and listed[0].get("resources") is None
    avail = await client.get(
        f"/marketplace/properties/{slug}/outlets/{o['id']}/availability?date={day(2)}&party=2"
    )
    assert avail.headers["cache-control"] == "no-store"
    seven = next(s for s in avail.json()["slots"] if s["time"] == "19:00")
    t2 = next(x for x in seven["resources"] if x["label"] == "T2")
    body = {
        "slug": slug,
        "outlet_id": o["id"],
        "date": day(2),
        "time": "19:00",
        "party_size": 2,
        "resource_ids": [t2["id"]],
        "occasion": "Anniversary",
    }
    made = await client.post("/customer/reservations", json=body, headers={**me, **idem()})
    assert made.status_code == 201, made.text
    m = made.json()
    assert m["status"] == "confirmed" and m["resources"] == [{"label": "T2", "zone": "Terrace"}]
    assert m["property"]["slug"] == slug and "guest_email" not in m
    # Someone else sees the table as gone, never who took it.
    again = (
        await client.get(
            f"/marketplace/properties/{slug}/outlets/{o['id']}/availability?date={day(2)}&party=2"
        )
    ).json()
    seven = next(s for s in again["slots"] if s["time"] == "19:00")
    assert (
        all(x["label"] != "T2" for x in seven["resources"])
        and "Ayanda" not in str(again)
        and "Thabo" not in str(again)
    )
    clash = await client.post("/customer/reservations", json=body, headers={**nosy, **idem()})
    assert clash.json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    # Online rules: party sizes, opening hours and lead time.
    for bad in (
        {"party_size": 7},
        {"time": "09:00"},
        {"date": day(0), "time": datetime.now(UTC).strftime("%H:%M")},
    ):
        refused = await client.post(
            "/customer/reservations", json={**body, "resource_ids": None, **bad}, headers={**me, **idem()}
        )
        assert refused.json()["error"]["code"] == "VALIDATION_FAILED", (bad, refused.text)
    mine = (await client.get("/customer/reservations", headers=me)).json()["data"]
    assert [x["reference"] for x in mine] == [m["reference"]]
    assert (await client.get("/customer/reservations", headers=nosy)).json()["data"] == []
    assert (
        await client.post(f"/customer/reservations/{m['reference']}/cancel", headers=nosy)
    ).status_code == 404
    cancelled = await client.post(f"/customer/reservations/{m['reference']}/cancel", headers=me)
    assert cancelled.json()["status"] == "cancelled"
    staff_view = (await client.get(f"/reservations?outlet_id={o['id']}&date={day(2)}", headers=gm)).json()[
        "data"
    ]
    assert staff_view[0]["channel"] == "marketplace" and staff_view[0]["status"] == "cancelled"


async def test_requests_wait_for_the_restaurant_and_unpublished_outlets_are_hidden(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    o = await restaurant(client, gm, requires_approval=True)
    hidden = await restaurant(client, gm, published=False)
    me = await traveller(client, mailbox, f"asker.{slug[-6:]}@example.com")
    assert [
        x["id"] for x in (await client.get(f"/marketplace/properties/{slug}/outlets")).json()["data"]
    ] == [o["id"]]
    assert (
        await client.get(
            f"/marketplace/properties/{slug}/outlets/{hidden['id']}/availability?date={day(2)}&party=2"
        )
    ).status_code == 404
    asked = await client.post(
        "/customer/reservations",
        json={"slug": slug, "outlet_id": o["id"], "date": day(2), "time": "19:00", "party_size": 2},
        headers={**me, **idem()},
    )
    assert asked.json()["status"] == "pending_approval"
    staff = (
        await client.get(f"/reservations?status=pending_approval&outlet_id={o['id']}", headers=gm)
    ).json()["data"][0]
    ok = await client.post(f"/reservations/{staff['id']}/confirm", json={}, headers={**gm, **idem()})
    assert ok.json()["status"] == "confirmed"
    assert any("confirmed" in x.subject.lower() and staff["reference"] in x.subject for x in mailbox.sent)
