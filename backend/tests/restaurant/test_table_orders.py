"""Guests order from their table (D120), and the included service on restaurant bills (D119)."""

from __future__ import annotations

from tests.api.test_gratuity import include
from tests.api.test_guest_phones import someone
from tests.api.test_room_service import idem
from tests.restaurant.test_service import Place, code, hotel_day, ids, place, zar


async def outlet_mode(p: Place, mode: str) -> None:
    keep = ("kind", "name", "published", "guest_selects_resource")
    r = await p.client.put(
        f"/outlets/{p.o['id']}",
        json={**{k: p.o[k] for k in keep}, "guest_orders": mode},
        headers={**p.gm, **idem()},
    )
    assert r.status_code == 200, r.text
    assert r.json()["guest_orders"] == mode


async def token(p: Place, label="T1") -> str:
    r = await p.client.get(f"/outlets/{p.o['id']}/table-codes", headers=p.gm)
    assert r.status_code == 200, r.text
    row = next(c for c in r.json()["data"] if c["label"] == label)
    assert row["qr_svg"].startswith("data:image/svg+xml")
    return row["url"].split("#t=")[1]


async def test_a_guest_orders_at_the_table_and_the_waiter_confirms(client, factory, mailbox):
    p = await place(client, factory)
    await include(client, p.gm)
    waiter = await factory.auth(p.hotel, "waiter")
    me, stranger = await someone(client, mailbox), await someone(client, mailbox, "Other Person")
    base = f"/customer/tables/{await token(p)}"
    view = (await client.get(base, headers=me)).json()
    assert view["table"] == "T1" and view["ordering"] == "ask_waiter" and view["bill"] is None
    assert view["service"]["percent_bp"] == 1000
    lines = [{"menu_item_id": p.items["Burger"], "quantity": 2}]
    assert (
        code(await client.post(f"{base}/quote", json={"lines": lines}, headers=me)) == "PRECONDITION_FAILED"
    )
    c = await p.check(waiter)
    menu = (await client.get(f"{base}/menu", headers=me)).json()
    assert menu["service"]["mode"] == "included"
    q = (await client.post(f"{base}/quote", json={"lines": lines}, headers=me)).json()
    assert (q["subtotal"], q["service"], q["fee"], q["total"]) == (zar(29000), zar(2900), zar(0), zar(31900))
    h = {**me, **idem()}
    body = {"lines": lines, "quoted_total": q["total"]}
    first = await client.post(f"{base}/orders", json=body, headers=h)
    assert first.status_code == 201, first.text
    assert (await client.post(f"{base}/orders", json=body, headers=h)).json() == first.json()
    bill = first.json()["bill"]
    assert bill["total"] == zar(31900) and [i["status"] for i in bill["items"]] == ["new"]
    # Someone else with the code can read the menu but not this party's bill.
    assert (await client.get(base, headers=stranger)).json()["bill"] is None
    assert code(await client.post(f"{base}/ask-bill", json={}, headers=stranger)) == "NOT_FOUND"
    # The waiter's own order does not carry the guest's along; the waiter sends that on purpose.
    r = (await p.order(waiter, c, ("Coke", 1))).json()
    assert {i["name"]: (i["status"], i["by_guest"]) for i in r["items"]} == {
        "Burger": ("new", True),
        "Coke": ("sent", False),
    }
    r = await p.post(waiter, f"/checks/{c['id']}/send")
    assert {i["status"] for i in r.json()["items"]} == {"sent"}

    asked = await client.post(f"{base}/ask-bill", json={"tip": zar(5000)}, headers=me)
    assert asked.json()["bill"]["bill_requested_at"]
    seen = await p.get(waiter, f"/checks/{c['id']}")
    assert seen["tip_offer"] == zar(5000) and seen["service"] == zar(3150) and seen["due"] == zar(34650)
    await p.till(waiter)
    paid = await p.pay(waiter, c, method="card_terminal", terminal_reference="AB1234", tip=zar(5000))
    assert paid.status_code == 200, paid.text
    assert paid.json()["status"] == "paid"
    # Staff get the service (no VAT here) and the extra tip; sales count neither.
    tips = await p.get(p.gm, f"/outlets/{p.o['id']}/tips")
    assert tips["people"][0]["owed"] == zar(8150)
    assert sorted(e["source"] for e in tips["entries"]) == ["service", "tip"]
    day = hotel_day()
    sales = await p.get(p.gm, f"/outlets/{p.o['id']}/sales?start={day}&end={day}")
    assert (sales["sales"], sales["service"], sales["tips"]) == (zar(31500), zar(3150), zar(5000))
    # The bill is closed, so the code no longer orders or shows it.
    done = (await client.get(base, headers=me)).json()
    assert done["bill"] is None and done["ordering"] == "ask_waiter"
    # Undoing the payment takes both back.
    pid = paid.json()["payments"][0]["id"]
    r = await p.post(p.gm, f"/checks/{c['id']}/payments/{pid}/reverse", {"reason": "Wrong card"})
    assert r.status_code == 200, r.text
    tips = await p.get(p.gm, f"/outlets/{p.o['id']}/tips")
    assert tips["people"][0]["owed"] == zar(0)
    # A manager may take the service off a bill, with a reason; a waiter may not.
    url = f"/checks/{c['id']}/service"
    no = {"include": False, "reason": "Long wait"}
    assert code(await p.post(waiter, url, no)) == "PERMISSION_DENIED"
    assert (await p.post(p.gm, url, no)).json()["total"] == zar(31500)


async def test_direct_orders_go_to_the_kitchen_but_alcohol_waits_for_an_age_check(client, factory, mailbox):
    p = await place(client, factory)
    await outlet_mode(p, "direct")
    r = await client.put(
        f"/stock/recipes/{p.items['Wine']}",
        json={"is_alcohol": True, "lines": []},
        headers={**p.gm, **idem()},
    )
    assert r.status_code == 200, r.text
    waiter = await factory.auth(p.hotel, "waiter")
    me = await someone(client, mailbox)
    c = await p.check(waiter)
    base = f"/customer/tables/{await token(p)}"
    lines = [{"menu_item_id": p.items[n], "quantity": 1} for n in ("Burger", "Wine")]
    r = await client.post(
        f"{base}/orders", json={"lines": lines, "quoted_total": zar(20500)}, headers={**me, **idem()}
    )
    assert r.status_code == 201, r.text
    assert {i["name"]: i["status"] for i in r.json()["bill"]["items"]} == {"Burger": "sent", "Wine": "new"}
    assert code(await p.post(waiter, f"/checks/{c['id']}/send")) == "AGE_CHECK_REQUIRED"
    r = await p.post(waiter, f"/checks/{c['id']}/send", {"age_confirmed": True})
    assert r.json()["age_checked"] and {i["status"] for i in r.json()["items"]} == {"sent"}
    stale = {"lines": lines[:1], "quoted_total": zar(1)}
    r = await client.post(f"{base}/orders", json=stale, headers={**me, **idem()})
    assert code(r) == "PRICE_CHANGED"


async def test_a_replaced_code_and_a_restaurant_that_takes_no_phone_orders(client, factory, mailbox):
    p = await place(client, factory)
    me = await someone(client, mailbox)
    old = await token(p)
    r = await client.post(f"/outlets/{p.o['id']}/table-codes/{ids(p.o)['T1']}/replace", headers=p.gm)
    assert r.status_code == 200, r.text
    assert code(await client.get(f"/customer/tables/{old}", headers=me)) == "NOT_FOUND"
    new = await token(p)
    assert (await client.get(f"/customer/tables/{new}", headers=me)).status_code == 200
    await outlet_mode(p, "off")
    assert code(await client.get(f"/customer/tables/{new}", headers=me)) == "NOT_FOUND"
    # Another property's manager cannot read or replace these codes.
    other = await factory.auth(await factory.hotel(), "general_manager")
    r = await client.get(f"/outlets/{p.o['id']}/table-codes", headers=other)
    assert code(r) == "NOT_FOUND"


async def test_a_menu_item_has_a_video(client, factory):
    p = await place(client, factory)
    url = f"/menu/items/{p.items['Burger']}/video"
    r = await client.post(url, json={"content_type": "video/mp4", "size_bytes": 1000}, headers=p.gm)
    assert r.status_code == 200, r.text
    assert r.json()["max_bytes"] == 30 * 1024 * 1024
    item = next(i for i in (await p.get(p.gm, "/menu/items"))["data"] if i["name"] == "Burger")
    assert item["video_url"]
    for bad in (
        {"content_type": "video/avi", "size_bytes": 1},
        {"content_type": "video/mp4", "size_bytes": 1 << 30},
    ):
        assert code(await client.post(url, json=bad, headers=p.gm)) == "VALIDATION_FAILED"
    assert (await client.delete(url, headers=p.gm)).status_code == 204
    assert code(await client.delete(url, headers=p.gm)) == "NOT_FOUND"
    waiter = await factory.auth(p.hotel, "waiter")
    assert code(await client.delete(url, headers=waiter)) == "PERMISSION_DENIED"
