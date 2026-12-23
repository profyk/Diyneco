"""Restaurant service (D117): a bill from the first drink to the approved till, with tips, bar
tabs, voids, split payments, room charges, stock, roles and tenancy."""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import text

from tests.api.test_ordering import idem, zar
from tests.api.test_reservations import restaurant
from tests.restaurant.test_floor import ids


def hotel_day() -> str:
    """Today at the hotel; around midnight the UTC date is another day."""
    return datetime.now(ZoneInfo("Africa/Johannesburg")).date().isoformat()


class Place:
    """One restaurant with a menu, stock and a team."""

    def __init__(self, client, hotel, outlet, items, gm):
        self.client, self.hotel, self.o, self.items, self.gm = client, hotel, outlet, items, gm

    async def post(self, who, url, body=None, key=None):
        return await self.client.post(url, json=body or {}, headers={**who, **(key or idem())})

    async def get(self, who, url):
        r = await self.client.get(url, headers=who)
        assert r.status_code == 200, r.text
        return r.json()

    async def check(self, who, table="T1", **body):
        r = await self.post(
            who, f"/outlets/{self.o['id']}/checks", body or {"resource_id": ids(self.o)[table], "covers": 2}
        )
        assert r.status_code == 201, r.text
        return r.json()

    async def order(self, who, check, *lines, send=True, **extra):
        return await self.post(
            who,
            f"/checks/{check['id']}/items",
            {
                "lines": [{"menu_item_id": self.items[n], "quantity": q} for n, q in lines],
                "send": send,
                **extra,
            },
        )

    async def till(self, who, amount=50000):
        r = await self.post(who, f"/outlets/{self.o['id']}/tills", {"float": zar(amount)})
        assert r.status_code == 201, r.text
        return r.json()

    async def pay(self, who, check, **body):
        return await self.post(who, f"/checks/{check['id']}/payments", body)


async def place(client, factory) -> Place:
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    outlet = await restaurant(client, gm)
    cat = (await client.post("/menu/categories", json={"name": "All"}, headers={**gm, **idem()})).json()
    items = {}
    for name, price, kind in (
        ("Burger", 14500, "food"),
        ("Wine", 6000, "beverage"),
        ("Coke", 2500, "beverage"),
    ):
        r = await client.post(
            "/menu/items",
            json={
                "name": name,
                "price": zar(price),
                "station_id": str(hotel.station_id),
                "category_id": cat["id"],
                "charge_category": kind,
            },
            headers={**gm, **idem()},
        )
        assert r.status_code == 201, r.text
        items[name] = r.json()["id"]
    return Place(client, hotel, outlet, items, gm)


def code(r) -> str:
    return r.json()["error"]["code"]


async def test_a_bill_from_order_to_approved_cash_up(client, factory):
    p = await place(client, factory)
    waiter = await factory.auth(p.hotel, "waiter")
    c = await p.check(waiter)
    assert c["status"] == "open" and c["table"]["label"] == "T1" and c["covers"] == 2
    c = (await p.order(waiter, c, ("Burger", 2), ("Coke", 1), send=False)).json()
    assert c["total"] == zar(31500) and {i["status"] for i in c["items"]} == {"new"}
    # No till yet, and items not sent: both are refused.
    assert code(await p.pay(waiter, c, method="cash")) == "OPEN_ORDERS"
    coke = next(i for i in c["items"] if i["name"] == "Coke")
    c = (await p.post(waiter, f"/checks/{c['id']}/items/{coke['id']}/void")).json()  # not sent: no reason
    assert c["total"] == zar(29000)
    sent = await p.post(waiter, f"/checks/{c['id']}/send")
    assert sent.status_code == 200, sent.text
    assert code(await p.pay(waiter, c, method="cash")) == "PRECONDITION_FAILED"
    # The kitchen sees it without prices, cooks it, and the waiter serves it.
    board = await p.get(p.gm, "/kitchen/tickets")
    ticket = board["data"][0]
    assert ticket["place"] == "Table T1" and [i["quantity"] for i in ticket["items"]] == [2]
    assert "price" not in str(board)
    item = ticket["items"][0]["id"]
    for action in ("start", "ready"):
        r = await p.post(p.gm, f"/kitchen/tickets/{item}/{action}")
        assert r.status_code == 200, r.text
    assert code(await p.post(p.gm, f"/kitchen/tickets/{item}/start")) == "INVALID_TRANSITION"
    c = (await p.post(waiter, f"/checks/{c['id']}/serve", {"item_ids": [item]})).json()
    assert [i["status"] for i in c["items"] if i["id"] == item] == ["served"]
    assert (await p.get(p.gm, "/kitchen/tickets"))["data"] == []
    # Split: R100 cash with a R10 tip out of R200, the rest by card with a R40 tip.
    till = await p.till(waiter)
    assert (
        code(await p.post(waiter, f"/outlets/{p.o['id']}/tills", {"float": zar(0)})) == "INVALID_TRANSITION"
    )
    c = (await p.pay(waiter, c, method="cash", amount=zar(10000), tip=zar(1000), tendered=zar(20000))).json()
    assert c["due"] == zar(19000) and c["payments"][0]["change"] == zar(9000) and c["status"] == "open"
    assert code(await p.pay(waiter, c, method="cash", amount=zar(19001))) == "AMOUNT_INVALID"
    assert code(await p.pay(waiter, c, method="card_terminal")) == "VALIDATION_FAILED"
    # The till cannot be counted while this waiter still has a bill open.
    count = {"counted_cash": zar(60500), "counted_card": zar(23000)}
    assert code(await p.post(waiter, f"/tills/{till['id']}/count", count)) == "OPEN_ORDERS"
    key = idem()
    body = {"method": "card_terminal", "terminal_reference": "SLIP-0042", "tip": zar(4000)}
    paid = await p.post(waiter, f"/checks/{c['id']}/payments", body, key)
    again = await p.post(waiter, f"/checks/{c['id']}/payments", body, key)
    assert paid.json() == again.json() and paid.json()["status"] == "paid"
    assert paid.json()["tips"] == zar(5000) and len(paid.json()["payments"]) == 2
    # Blind count: the waiter is not told what the till should hold; the manager is.
    out = await p.post(
        waiter, f"/tills/{till['id']}/movements", {"kind": "paid_out", "amount": zar(500), "reason": "Ice"}
    )
    assert out.json()["expected_cash"] is None
    mine = (await p.get(waiter, f"/outlets/{p.o['id']}/tills"))["data"][0]
    theirs = (await p.get(p.gm, f"/outlets/{p.o['id']}/tills"))["data"][0]
    assert mine["expected_cash"] is None and theirs["expected_cash"] == zar(60500)
    short = {"counted_cash": zar(60000), "counted_card": zar(23000), "note": "R5 short"}
    counted = (await p.post(waiter, f"/tills/{till['id']}/count", short)).json()
    assert counted["status"] == "counted" and counted["cash_difference"] == zar(-500)
    assert counted["card_difference"] == zar(0)
    assert code(await p.post(waiter, f"/tills/{till['id']}/approve")) == "PERMISSION_DENIED"
    assert code(await p.post(p.gm, f"/tills/{till['id']}/approve")) == "REASON_REQUIRED"
    done = await p.post(p.gm, f"/tills/{till['id']}/approve", {"note": "Recount agreed"})
    assert done.json()["status"] == "approved", done.text
    # The figures add up.
    day = hotel_day()
    report = await p.get(p.gm, f"/outlets/{p.o['id']}/sales?start={day}&end={day}")
    assert report["sales"] == zar(29000) and report["tips"] == zar(5000)
    assert {m["method"]: m["amount"]["amount_minor"] for m in report["by_method"]} == {
        "cash": 10000,
        "card_terminal": 19000,
    }


async def test_a_manager_cannot_approve_their_own_till(client, factory):
    p = await place(client, factory)
    till = await p.till(p.gm)
    count = {"counted_cash": zar(50000), "counted_card": zar(0)}
    assert (await p.post(p.gm, f"/tills/{till['id']}/count", count)).status_code == 200
    assert code(await p.post(p.gm, f"/tills/{till['id']}/approve")) == "SELF_APPROVAL"


async def test_tips_go_to_the_waiter_and_are_shared_and_paid_once(client, factory):
    p = await place(client, factory)
    waiter, bar = await factory.auth(p.hotel, "waiter"), await factory.auth(p.hotel, "bartender")
    w, b = (str(p.hotel.users[r].user_id) for r in ("waiter", "bartender"))
    url = f"/outlets/{p.o['id']}/tips"
    c = await p.check(waiter)
    c = (await p.order(waiter, c, ("Burger", 1))).json()
    till = await p.till(bar)
    # The bartender takes the money; the tip is still the waiter's.
    await p.pay(bar, c, method="cash", tip=zar(3000))
    mine = await p.get(waiter, url)
    assert [(x["user"]["id"], x["owed"]) for x in mine["people"]] == [(w, zar(3000))]
    assert (await p.get(bar, url))["people"] == []
    give = {"from_user_id": w, "shares": [{"user_id": b, "amount": zar(1000)}]}
    assert code(await p.post(bar, f"{url}/share", give)) == "PERMISSION_DENIED"
    too_much = {"from_user_id": w, "shares": [{"user_id": b, "amount": zar(3001)}]}
    assert code(await p.post(waiter, f"{url}/share", too_much)) == "AMOUNT_INVALID"
    stranger = {"from_user_id": w, "shares": [{"user_id": str(uuid.uuid4()), "amount": zar(1)}]}
    assert code(await p.post(waiter, f"{url}/share", stranger)) == "NOT_FOUND"
    assert (await p.post(waiter, f"{url}/share", give)).status_code == 200
    pay = {"user_id": w, "amount": zar(2000), "paid_by": "till", "shift_id": till["id"]}
    assert code(await p.post(waiter, f"{url}/payouts", pay)) == "PERMISSION_DENIED"
    # Two managers press the button at once: the tips are paid once.
    both = await asyncio.gather(p.post(p.gm, f"{url}/payouts", pay), p.post(p.gm, f"{url}/payouts", pay))
    assert sorted(r.status_code for r in both)[0] == 200 and sum(r.status_code == 200 for r in both) == 1
    people = {x["user"]["id"]: x for x in (await p.get(p.gm, url))["people"]}
    assert people[w]["owed"] == zar(0) and people[w]["paid_out"] == zar(2000)
    assert people[b]["owed"] == zar(1000)
    # The cash left the till: 500 float + 145 + 30 tip - 20 paid out.
    now = (await p.get(p.gm, f"/outlets/{p.o['id']}/tills"))["data"][0]
    assert now["expected_cash"] == zar(50000 + 14500 + 3000 - 2000)


async def test_a_bar_tab_needs_an_age_check_and_can_move_to_a_table(client, factory):
    p = await place(client, factory)
    bar = await factory.auth(p.hotel, "bartender")
    r = await client.put(
        f"/stock/recipes/{p.items['Wine']}", json={"is_alcohol": True, "lines": []}, headers=p.gm
    )
    assert r.status_code == 200, r.text
    both = await p.post(
        bar, f"/outlets/{p.o['id']}/checks", {"label": "Thabo", "resource_id": ids(p.o)["T1"]}
    )
    assert code(both) == "VALIDATION_FAILED"
    tab = await p.check(bar, label="Thabo, blue shirt")
    assert tab["kind"] == "tab" and tab["table"] is None
    assert (await p.order(bar, tab, ("Coke", 1))).status_code == 200
    refused = await p.order(bar, tab, ("Wine", 1))
    assert code(refused) == "AGE_CHECK_REQUIRED" and refused.json()["error"]["details"]["items"] == ["Wine"]
    ok = await p.order(bar, tab, ("Wine", 1), age_confirmed=True)
    assert ok.json()["age_checked"] is True and ok.json()["total"] == zar(8500)
    assert (await p.order(bar, tab, ("Wine", 1))).status_code == 200  # asked once per bill
    moved = await client.patch(f"/checks/{tab['id']}", json={"resource_id": ids(p.o)["T2"]}, headers=bar)
    assert moved.json()["kind"] == "table" and moved.json()["table"]["label"] == "T2", moved.text
    waiter = await factory.auth(p.hotel, "waiter")
    handed = await client.patch(
        f"/checks/{tab['id']}", json={"server_id": str(p.hotel.users["waiter"].user_id)}, headers=waiter
    )
    assert handed.json()["server"]["id"] == str(p.hotel.users["waiter"].user_id)


async def test_stock_follows_deliveries_sales_voids_waste_and_counts(client, factory, owner_engine):
    p = await place(client, factory)
    waiter = await factory.auth(p.hotel, "waiter")

    async def add(**body):
        r = await client.post("/stock/items", json=body, headers=p.gm)
        assert r.status_code == 201, r.text
        return r.json()

    async def held(item):
        rows = (await p.get(p.gm, "/stock/items"))["data"]
        return next(x for x in rows if x["id"] == item["id"])

    supplier = (await client.post("/stock/suppliers", json={"name": "Karoo Meat"}, headers=p.gm)).json()
    patty = await add(name="Beef patty", area="kitchen", unit="each", reorder_milli=5000, par_milli=20000)
    assert patty["low"] and patty["to_order_milli"] == 20000
    twice = await client.post(
        "/stock/items", json={"name": "beef PATTY", "area": "kitchen", "unit": "each"}, headers=p.gm
    )
    assert code(twice) == "VALIDATION_FAILED"

    async def deliver(qty, cost):
        line = {"stock_item_id": patty["id"], "quantity_milli": qty, "unit_cost": zar(cost)}
        r = await p.post(
            p.gm, "/stock/receipts", {"supplier_id": supplier["id"], "reference": "INV-9", "lines": [line]}
        )
        assert r.status_code == 200, r.text

    await deliver(10000, 2000)
    await deliver(10000, 3000)
    now = await held(patty)
    assert now["on_hand_milli"] == 20000 and now["unit_cost"] == zar(2500) and now["value"] == zar(50000)
    recipe = {"is_alcohol": False, "lines": [{"stock_item_id": patty["id"], "quantity_milli": 2000}]}
    r = await client.put(f"/stock/recipes/{p.items['Burger']}", json=recipe, headers=p.gm)
    assert r.json()["cost"] == zar(5000), r.text
    assert code(await client.delete(f"/stock/items/{patty['id']}", headers=p.gm)) == "INVALID_TRANSITION"
    # Two bills send burgers at once: both come out of stock.
    a, b = await p.check(waiter, "T1"), await p.check(waiter, "T2")
    sent = await asyncio.gather(p.order(waiter, a, ("Burger", 1)), p.order(waiter, b, ("Burger", 2)))
    assert [x.status_code for x in sent] == [200, 200]
    assert (await held(patty))["on_hand_milli"] == 14000
    # A void needs a manager and a reason once sent, and may put the ingredients back.
    item = sent[1].json()["items"][0]["id"]
    url = f"/checks/{b['id']}/items/{item}/void"
    assert code(await p.post(waiter, url, {"reason": "Wrong"})) == "PERMISSION_DENIED"
    assert code(await p.post(p.gm, url)) == "REASON_REQUIRED"
    assert (await p.post(p.gm, url, {"reason": "Wrong table", "restock": True})).json()["total"] == zar(0)
    assert (await held(patty))["on_hand_milli"] == 18000
    await p.post(
        p.gm, "/stock/waste", {"stock_item_id": patty["id"], "quantity_milli": 1500, "reason": "Off"}
    )
    await p.post(p.gm, "/stock/counts", {"lines": [{"stock_item_id": patty["id"], "counted_milli": 4000}]})
    now = await held(patty)
    assert now["on_hand_milli"] == 4000 and now["low"]
    moves = (await p.get(p.gm, f"/stock/items/{patty['id']}/movements"))["data"]
    assert sum(m["quantity_milli"] for m in moves) == 4000 and moves[0]["balance_milli"] == 4000
    assert {m["kind"] for m in moves} == {"received", "sold", "returned", "wasted", "counted"}
    # Stock is not the waiter's business.
    assert code(await client.get("/stock/items", headers=waiter)) == "PERMISSION_DENIED"


async def test_a_bill_can_go_on_the_guests_room(client, factory):
    p = await place(client, factory)
    waiter = await factory.auth(p.hotel, "waiter")
    stay = await factory.stay_with_folio(p.hotel)  # "Test Guest" in the first room, R150 owed
    rooms = (await client.get("/rooms", headers=p.gm)).json()["data"]
    number = next(r["number"] for r in rooms if r["id"] == str(p.hotel.room_ids[0]))
    c = (await p.order(waiter, await p.check(waiter), ("Burger", 1), ("Coke", 2))).json()
    wrong_name = await p.pay(waiter, c, method="room_charge", room_number=number, surname="Smith")
    wrong_room = await p.pay(waiter, c, method="room_charge", room_number="9999", surname="Guest")
    assert code(wrong_name) == code(wrong_room) == "NO_ACTIVE_STAY"
    assert wrong_name.json()["error"]["message"] == wrong_room.json()["error"]["message"]
    paid = await p.pay(waiter, c, method="room_charge", room_number=number, surname="guest")
    assert paid.status_code == 200 and paid.json()["status"] == "paid", paid.text
    folio = (await client.get(f"/folios/{stay['stay_id']}", headers=p.gm)).json()
    assert "Burger" in str(folio) and "34500" in str(folio)  # 150 + 145 + 50
    undo = await p.post(
        p.gm, f"/checks/{c['id']}/payments/{paid.json()['payments'][0]['id']}/reverse", {"reason": "Oops"}
    )
    assert code(undo) == "INVALID_TRANSITION"


async def test_a_payment_is_reversed_not_changed(client, factory, owner_engine):
    p = await place(client, factory)
    waiter = await factory.auth(p.hotel, "waiter")
    c = (await p.order(waiter, await p.check(waiter), ("Burger", 1))).json()
    await p.till(waiter)
    c = (await p.pay(waiter, c, method="cash", tip=zar(500))).json()
    url = f"/checks/{c['id']}/payments/{c['payments'][0]['id']}/reverse"
    assert code(await p.post(waiter, url, {"reason": "Wrong"})) == "PERMISSION_DENIED"
    back = (await p.post(p.gm, url, {"reason": "Paid by card"})).json()
    assert back["status"] == "open" and back["due"] == zar(14500) and len(back["payments"]) == 2
    assert code(await p.post(p.gm, url, {"reason": "Again"})) == "INVALID_TRANSITION"
    tips = await p.get(waiter, f"/outlets/{p.o['id']}/tips")
    assert tips["people"][0]["owed"] == zar(0)
    paid = await p.pay(waiter, back, method="card_terminal", terminal_reference="SLIP-77")
    assert paid.json()["status"] == "paid"
    till = (await p.get(p.gm, f"/outlets/{p.o['id']}/tills"))["data"][0]
    assert till["expected_cash"] == zar(50000) and till["expected_card"] == zar(14500)
    async with owner_engine.connect() as conn:
        for table in ("check_payments", "tip_entries", "till_movements", "stock_movements"):
            grants = (
                await conn.execute(
                    text(
                        "SELECT count(*) FROM information_schema.role_table_grants WHERE table_schema = 'app' "
                        "AND table_name = :t AND grantee = 'diyneco_api' AND privilege_type IN ('UPDATE','DELETE')"
                    ),
                    {"t": table},
                )
            ).scalar_one()
            assert grants == 0, table


async def test_two_people_cannot_take_the_same_money(client, factory):
    p = await place(client, factory)
    waiter, bar = await factory.auth(p.hotel, "waiter"), await factory.auth(p.hotel, "bartender")
    c = (await p.order(waiter, await p.check(waiter), ("Burger", 1))).json()
    await p.till(waiter)
    await p.till(bar)
    got = await asyncio.gather(p.pay(waiter, c, method="cash"), p.pay(bar, c, method="cash"))
    assert sorted(r.status_code for r in got) == [200, 409]


async def test_other_hotels_and_roles_see_nothing(client, factory):
    p = await place(client, factory)
    waiter = await factory.auth(p.hotel, "waiter")
    c = (await p.order(waiter, await p.check(waiter), ("Burger", 1))).json()
    till = await p.till(waiter)
    them = await factory.auth(await factory.hotel(), "general_manager")
    assert (await client.get(f"/checks/{c['id']}", headers=them)).status_code == 404
    assert (await client.get(f"/outlets/{p.o['id']}/checks", headers=them)).status_code == 404
    assert (await client.get(f"/outlets/{p.o['id']}/tips", headers=them)).status_code == 404
    assert (await p.pay(them, c, method="cash")).status_code == 404
    count = {"counted_cash": zar(1), "counted_card": zar(0)}
    assert (await p.post(them, f"/tills/{till['id']}/count", count)).status_code == 404
    assert (await p.get(them, "/kitchen/tickets"))["data"] == []
    item = c["items"][0]["id"]
    assert (await p.post(them, f"/kitchen/tickets/{item}/ready")).status_code == 404
    # A colleague cannot count someone else's till, and the kitchen takes no money.
    bar = await factory.auth(p.hotel, "bartender")
    assert (await p.post(bar, f"/tills/{till['id']}/count", count)).status_code == 404
    cook = await factory.auth(p.hotel, "kitchen_staff")
    assert code(await p.pay(cook, c, method="cash")) == "PERMISSION_DENIED"
    voided = await p.post(waiter, f"/checks/{c['id']}/void", {"reason": "Left"})
    assert code(voided) == "PERMISSION_DENIED"
    voided = await p.post(p.gm, f"/checks/{c['id']}/void", {"reason": "Guests left"})
    assert voided.json()["status"] == "voided"
