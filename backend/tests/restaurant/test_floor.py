"""Floor plans, the live floor, walk-ins and the waitlist (R2, D116): versions that never change,
no table drawn twice, tenancy and roles, a table is never given to two parties, and a traveller
picks a table on the published plan."""

from __future__ import annotations

import asyncio
import uuid

from sqlalchemy import text

from tests.api.test_care import traveller
from tests.api.test_marketplace import live_property
from tests.api.test_reservations import day, reserve, restaurant
from tests.api.test_room_service import idem


def ids(outlet) -> dict[str, str]:
    return {x["label"]: x["id"] for x in outlet["resources"]}


def table(rid: str, x: int = 40, y: int = 40) -> dict:
    return {"kind": "table", "shape": "circle", "x": x, "y": y, "w": 80, "h": 80, "resource_id": rid}


def plan(*objects, name="Inside", **extra) -> dict:
    return {"name": name, "width": 800, "height": 600, "objects": list(objects), **extra}


async def floor_of(client, gm, o) -> dict:
    r = await client.get(f"/outlets/{o['id']}/floor", headers=gm)
    assert r.status_code == 200, r.text
    return r.json()


async def state(client, gm, o, label) -> dict:
    return next(t for t in (await floor_of(client, gm, o))["tables"] if t["label"] == label)


async def seat(client, gm, o, **body):
    return await client.post(
        f"/outlets/{o['id']}/walk-ins", json={"party_size": 2, **body}, headers={**gm, **idem()}
    )


async def test_saving_a_plan_writes_versions_and_never_overwrites_someone_elses(
    client, factory, owner_engine
):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm)
    t = ids(o)
    url = f"/outlets/{o['id']}/floor-plans"
    wall = {"kind": "wall", "x": 0, "y": 0, "w": 800, "h": 10}
    first = await client.post(url, json=plan(table(t["T1"]), wall), headers=gm)
    assert first.status_code == 201, first.text
    p = first.json()
    assert p["number"] == 1 and len(p["objects"]) == 2
    # A reservation keeps the version it was made on.
    r = (await reserve(client, gm, o)).json()
    moved = await client.put(
        f"{url}/{p['id']}", json=plan(table(t["T1"], x=300), wall, base_version=1), headers=gm
    )
    assert moved.status_code == 200 and moved.json()["number"] == 2, moved.text
    stale = await client.put(f"{url}/{p['id']}", json=plan(wall, base_version=1), headers=gm)
    assert stale.status_code == 412, stale.text
    async with owner_engine.connect() as conn:
        kept = (
            await conn.execute(
                text("SELECT floor_plan_version_id FROM app.reservations WHERE id = :r"), {"r": r["id"]}
            )
        ).scalar_one()
    assert str(kept) == p["version_id"]
    # Upstairs and downstairs are plans of their own, lowest level first, joined by stairs.
    stairs = {"kind": "stairs", "x": 700, "y": 500, "w": 80, "h": 90, "label": "Up"}
    up = await client.post(url, json=plan(table(t["T2"]), stairs, name="Loft", level=1), headers=gm)
    assert up.status_code == 201 and up.json()["level_name"] == "Upstairs", up.text
    await client.post(url, json=plan(stairs, name="Cellar", level=-1), headers=gm)
    levels = (await client.get(url, headers=gm)).json()["data"]
    assert [(x["name"], x["level_name"]) for x in levels] == [
        ("Cellar", "Downstairs"),
        ("Inside", "Ground floor"),
        ("Loft", "Upstairs"),
    ]
    listed = [x for x in levels if x["name"] == "Inside"]
    assert [x["number"] for x in listed] == [2] and listed[0]["objects"][0]["x"] == 300


async def test_a_plan_only_holds_this_outlets_tables_once_and_inside_the_canvas(client, factory):
    hotel, other = await factory.hotel(), await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    them = await factory.auth(other, "general_manager")
    rec = await factory.auth(hotel, "receptionist")
    o, theirs = await restaurant(client, gm), await restaurant(client, them)
    t = ids(o)
    url = f"/outlets/{o['id']}/floor-plans"
    for bad in (
        plan(table(t["T1"]), table(t["T1"], x=200)),
        plan(table(ids(theirs)["T1"])),
        plan(table(str(uuid.uuid4()))),
        plan(table(t["T1"], x=790)),
        plan({"kind": "wall", "x": 0, "y": 0, "w": 50, "h": 10, "resource_id": t["T1"]}),
        plan({**table(t["T1"]), "resource_id": None}),
    ):
        refused = await client.post(url, json=bad, headers=gm)
        assert refused.json()["error"]["code"] == "VALIDATION_FAILED", refused.text
    made = (await client.post(url, json=plan(table(t["T1"])), headers=gm)).json()
    # The same table cannot also stand on the terrace, and names are unique.
    twice = await client.post(url, json=plan(table(t["T1"]), name="Terrace"), headers=gm)
    assert twice.json()["error"]["code"] == "VALIDATION_FAILED"
    same = await client.post(url, json=plan(name="inside"), headers=gm)
    assert same.json()["error"]["code"] == "VALIDATION_FAILED"
    # Other hotels see nothing; the desk reads the floor but does not draw it.
    assert (await client.get(url, headers=them)).status_code == 404
    assert (await client.get(f"/outlets/{o['id']}/floor", headers=them)).status_code == 404
    assert (await client.delete(f"{url}/{made['id']}", headers=them)).status_code == 404
    assert (await client.get(url, headers=rec)).status_code == 200
    drawn = await client.post(url, json=plan(name="Bar"), headers=rec)
    assert drawn.json()["error"]["code"] == "PERMISSION_DENIED"
    # A table removed from the outlet disappears from the drawing.
    assert (await client.delete(f"/outlets/{o['id']}/resources/{t['T1']}", headers=gm)).status_code == 204
    assert (await client.get(url, headers=gm)).json()["data"][0]["objects"] == []
    assert (await client.delete(f"{url}/{made['id']}", headers=gm)).status_code == 204
    assert (await client.get(url, headers=gm)).json()["data"] == []


async def test_walk_ins_take_a_free_table_and_the_floor_follows(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, buffer_minutes=30)
    t = ids(o)
    assert {x["state"] for x in (await floor_of(client, gm, o))["tables"]} == {"free"}
    first = await seat(client, gm, o, guest_name="Naledi M")
    assert first.status_code == 201, first.text
    r = first.json()
    assert r["status"] == "seated" and r["channel"] == "walk_in"
    assert [x["label"] for x in r["resources"]] == ["T1"]
    now = await state(client, gm, o, "T1")
    assert now["state"] == "seated" and now["current"]["guest_name"] == "Naledi M"
    taken = await seat(client, gm, o, resource_ids=[t["T1"]])
    assert taken.json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    assert [x["label"] for x in (await seat(client, gm, o)).json()["resources"]] == ["T2"]
    assert (await seat(client, gm, o)).json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    # They leave: the table is being cleared, so it is not given automatically, but the host
    # can seat someone there once it is ready.
    left = await client.post(f"/reservations/{r['id']}/complete", json={}, headers={**gm, **idem()})
    assert left.json()["status"] == "completed"
    assert (await state(client, gm, o, "T1"))["state"] == "turnover"
    assert (await seat(client, gm, o)).json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    ready = await seat(client, gm, o, resource_ids=[t["T1"]])
    assert ready.status_code == 201, ready.text


async def test_a_party_that_stays_late_keeps_its_table(client, factory, owner_engine):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "T1"),))
    r = (await seat(client, gm, o)).json()
    async with owner_engine.begin() as conn:
        for table_name, column in (("reservations", "id"), ("resource_bookings", "reservation_id")):
            await conn.execute(
                text(
                    f"UPDATE app.{table_name} SET starts_at = now() - interval '3 hours', "
                    f"ends_at = now() - interval '1 hour' WHERE {column} = :r"
                ),
                {"r": r["id"]},
            )
    assert (await state(client, gm, o, "T1"))["state"] == "seated"
    for body in ({}, {"resource_ids": [ids(o)["T1"]]}):
        assert (await seat(client, gm, o, **body)).json()["error"]["code"] == "SLOT_NOT_AVAILABLE"


async def test_two_hosts_seating_at_once_never_share_a_table(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    o = await restaurant(client, gm, tables=((2, "T1"), (2, "T2")))
    results = await asyncio.gather(*[seat(client, gm, o) for _ in range(5)])
    won = [x.json()["resources"][0]["label"] for x in results if x.status_code == 201]
    assert sorted(won) == ["T1", "T2"], [x.text for x in results]
    assert all(x.json()["error"]["code"] == "SLOT_NOT_AVAILABLE" for x in results if x.status_code != 201)


async def test_the_waitlist_from_waiting_to_the_table(client, factory):
    hotel, other = await factory.hotel(), await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    them = await factory.auth(other, "general_manager")
    o = await restaurant(client, gm)
    url = f"/outlets/{o['id']}/waitlist"
    added = []
    for name in ("First Party", "Second Party", "Third Party"):
        w = await client.post(
            url, json={"guest_name": name, "party_size": 3, "quoted_minutes": 20}, headers=gm
        )
        assert w.status_code == 201, w.text
        added.append(w.json())
    assert [x["guest_name"] for x in (await floor_of(client, gm, o))["waitlist"]] == [
        "First Party",
        "Second Party",
        "Third Party",
    ]
    assert (await client.get(url, headers=them)).status_code == 404
    assert (await client.post(f"/waitlist/{added[0]['id']}/notify", headers=them)).status_code == 404
    called = await client.post(f"/waitlist/{added[0]['id']}/notify", headers=gm)
    assert called.json()["status"] == "notified" and called.json()["notified_at"]
    seated = await seat(client, gm, o, party_size=3, waitlist_entry_id=added[0]["id"])
    assert seated.status_code == 201 and seated.json()["guest_name"] == "First Party", seated.text
    again = await seat(client, gm, o, party_size=3, waitlist_entry_id=added[0]["id"])
    assert again.json()["error"]["code"] == "INVALID_TRANSITION"
    assert (await client.post(f"/waitlist/{added[1]['id']}/leave", headers=gm)).json()["status"] == "left"
    late = await client.post(f"/waitlist/{added[1]['id']}/cancel", headers=gm)
    assert late.json()["error"]["code"] == "INVALID_TRANSITION"
    # A failed seating leaves the party waiting.
    full = await seat(client, gm, o, party_size=3, waitlist_entry_id=added[2]["id"])
    assert full.json()["error"]["code"] == "SLOT_NOT_AVAILABLE"
    assert [x["guest_name"] for x in (await client.get(url, headers=gm)).json()["data"]] == ["Third Party"]


async def test_a_traveller_chooses_a_table_on_the_plan_and_staff_seat_them(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    """End to end: draw the plan, choose on it, reserve, and appear in the restaurant's book."""
    _hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    o = await restaurant(client, gm, guest_selects_resource=True, tables=((2, "T1"), (4, "T2"), (6, "Staff")))
    t = ids(o)
    hidden = await client.put(
        f"/outlets/{o['id']}/resources/{t['Staff']}",
        json={"label": "Staff", "max_capacity": 6, "online": False},
        headers=gm,
    )
    assert hidden.status_code == 200
    drawn = await client.post(
        f"/outlets/{o['id']}/floor-plans",
        json=plan(table(t["T1"]), table(t["T2"], x=200), table(t["Staff"], x=400)),
        headers=gm,
    )
    assert drawn.status_code == 201, drawn.text
    base = f"/marketplace/properties/{slug}/outlets/{o['id']}"
    seen = (await client.get(f"{base}/floor-plans")).json()["data"]
    assert [(x["label"], x["resource_id"]) for x in seen[0]["objects"]] == [
        ("T1", t["T1"]),
        ("T2", t["T2"]),
        ("Staff", None),
    ]
    me = await traveller(client, mailbox, f"plan.{slug[-6:]}@example.com")
    pick = {
        "slug": slug,
        "outlet_id": o["id"],
        "date": day(2),
        "time": "19:00",
        "party_size": 2,
        "resource_ids": [seen[0]["objects"][1]["resource_id"]],
    }
    made = await client.post("/customer/reservations", json=pick, headers={**me, **idem()})
    assert made.status_code == 201 and made.json()["resources"][0]["label"] == "T2", made.text
    book = (await client.get(f"/reservations?outlet_id={o['id']}&date={day(2)}", headers=gm)).json()["data"]
    assert [(x["reference"], x["channel"]) for x in book] == [(made.json()["reference"], "marketplace")]
    # Where the restaurant assigns tables, or the outlet is not published, there is no plan.
    quiet = await restaurant(client, gm)
    none = await client.get(f"/marketplace/properties/{slug}/outlets/{quiet['id']}/floor-plans")
    assert none.json()["data"] == []
    secret = await restaurant(client, gm, published=False)
    gone = await client.get(f"/marketplace/properties/{slug}/outlets/{secret['id']}/floor-plans")
    assert gone.status_code == 404
