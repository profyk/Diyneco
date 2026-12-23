"""Included service and tips of the guest's choice (D119), through every bill they touch."""

from __future__ import annotations

from tests.api.test_admin import platform
from tests.api.test_guest_phones import join, someone
from tests.api.test_ordering import cart, idem, setup, zar


def code(r) -> str:
    return r.json()["error"]["code"]


async def include(client, gm, *areas, bp=1000):
    for area in areas or ("room_service", "restaurant"):
        r = await client.put(f"/gratuities/{area}", json={"mode": "included", "percent_bp": bp}, headers=gm)
        assert r.status_code == 200, r.text


async def test_diyneco_default_is_ten_percent_and_a_property_can_change_it(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    for area in ("room_service", "restaurant"):
        r = await client.delete(f"/gratuities/{area}", headers=gm)  # back to Diyneco's default
        assert r.status_code == 200, r.text
    rules = {x["area"]: x for x in r.json()["data"]}
    assert rules["room_service"]["mode"] == rules["restaurant"]["mode"] == "included"
    assert rules["restaurant"]["percent_bp"] == 1000 and rules["restaurant"]["own"] is False
    assert rules["extras"]["mode"] == "ask" and rules["extras"]["suggested_bp"] == [1000, 1500, 2000]
    r = await client.put(
        "/gratuities/restaurant", json={"mode": "ask", "suggested_bp": [1500, 1000]}, headers=gm
    )
    mine = next(x for x in r.json()["data"] if x["area"] == "restaurant")
    assert mine == {
        "area": "restaurant", "mode": "ask", "percent_bp": 0, "suggested_bp": [1000, 1500], "own": True,
    }  # fmt: skip
    # Spa and similar are never compulsory, and a percentage goes only with included service.
    for area, body in (
        ("extras", {"mode": "included", "percent_bp": 1000}),
        ("restaurant", {"mode": "included"}),
        ("restaurant", {"mode": "off", "percent_bp": 1000}),
        ("restaurant", {"mode": "included", "percent_bp": 3001}),
    ):
        r = await client.put(f"/gratuities/{area}", json=body, headers=gm)
        assert code(r) == "VALIDATION_FAILED"
    waiter = await factory.auth(hotel, "receptionist")
    r = await client.put("/gratuities/restaurant", json={"mode": "off"}, headers=waiter)
    assert code(r) == "PERMISSION_DENIED"
    other = await factory.hotel()
    seen = (await client.get("/gratuities", headers=await factory.auth(other, "general_manager"))).json()
    assert next(x for x in seen["data"] if x["area"] == "restaurant")["mode"] == "off"  # its own, not ours


async def test_diyneco_admin_edits_the_default(client, factory):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "general_manager")
    admin = await platform(factory)
    body = {"mode": "ask", "suggested_bp": [500]}
    assert code(await client.put("/admin/gratuities/extras", json=body, headers=gm)) == "PERMISSION_DENIED"
    try:
        r = await client.put("/admin/gratuities/extras", json=body, headers=admin)
        assert r.status_code == 200, r.text
        rules = (await client.get("/gratuities", headers=gm)).json()["data"]
        assert next(x for x in rules if x["area"] == "extras")["suggested_bp"] == [500]
    finally:
        await client.put(
            "/admin/gratuities/extras",
            json={"mode": "ask", "suggested_bp": [1000, 1500, 2000]},
            headers=admin,
        )


async def test_room_service_shows_adds_and_reverses_the_service(client, factory, owner_engine, mailbox):
    """2 burgers + 2 cokes = R310, 10% service R31, fee R50: R391. VAT is inside every part."""
    hotel, gm, tablet, items, stay = await setup(client, factory, owner_engine)
    await include(client, gm)
    menu = (await client.get("/guest/menu", headers=tablet)).json()
    assert menu["service"]["mode"] == "included" and menu["service"]["percent_bp"] == 1000
    q = (await client.post("/guest/orders/quote", json={"lines": cart(items)}, headers=tablet)).json()
    assert (q["subtotal"], q["service"], q["fee"], q["total"]) == (
        zar(31000), zar(3100), zar(5000), zar(39100),
    )  # fmt: skip
    old_total = {"lines": cart(items), "quoted_total": zar(36000)}
    assert code(await client.post("/guest/orders", json=old_total, headers={**tablet, **idem()})) == (
        "PRICE_CHANGED"
    )
    r = await client.post(
        "/guest/orders", json={**old_total, "quoted_total": zar(39100)}, headers={**tablet, **idem()}
    )
    assert r.status_code == 201, r.text
    order = (await client.get(f"/orders/{r.json()['id']}", headers=gm)).json()
    folio = (await client.get("/guest/folio", headers=tablet)).json()
    assert folio["totals"]["food_and_beverage"] == zar(36000) and folio["totals"]["other"] == zar(3100)
    # Taking the burgers off takes exactly their service off: R29 of the R31.
    boss = await factory.step_up(hotel, "general_manager", gm)
    burger = next(i for i in order["items"] if i["name"] == "Chicken Burger")
    r = await client.post(
        f"/orders/{order['id']}/items/{burger['id']}/void",
        json={"reason": "Sold out"},
        headers={**boss, **idem()},
    )
    assert r.status_code == 200, r.text
    after = r.json()
    assert (after["subtotal"], after["service"], after["total"]) == (zar(2000), zar(200), zar(7200))
    folio = (await client.get("/guest/folio", headers=tablet)).json()
    assert folio["totals"]["other"] == zar(200) and folio["totals"]["food_and_beverage"] == zar(7000)
    # The guest offers a tip of their own choice on the whole stay; reception sees it.
    me = await someone(client, mailbox)
    mine, _ = await join(client, tablet, me)
    assert mine["tips"]["mode"] == "ask"
    r = await client.post(f"/customer/stays/{mine['id']}/tip", json={"tip": zar(10000)}, headers=me)
    assert r.json()["tip_offer"] == zar(10000)
    assert (await client.get(f"/stays/{stay['id']}", headers=gm)).json()["tip_offer"] == zar(10000)
    r = await client.post(f"/customer/stays/{mine['id']}/tip", json={}, headers=me)
    assert r.json()["tip_offer"] is None
