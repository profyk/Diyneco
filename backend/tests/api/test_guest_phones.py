"""A guest's own phone beside the room tablet (D118): one stay, two screens, ending together."""

from __future__ import annotations

import uuid

from sqlalchemy import text

from tests.api.test_care import _book, traveller
from tests.api.test_marketplace import live_property
from tests.api.test_ordering import cart, idem, set_settings, setup, zar


def code(r) -> str:
    return r.json()["error"]["code"]


async def someone(client, mailbox, name="Thabo Nkosi"):
    return await traveller(client, mailbox, f"phone.{uuid.uuid4().hex[:10]}@example.com", name)


async def join(client, tablet, me):
    shown = await client.post("/guest/phone-code", headers=tablet)
    assert shown.status_code == 200, shown.text
    c = shown.json()
    assert c["url"].endswith("#code=" + c["code"].replace(" ", ""))
    assert c["qr_svg"].startswith("data:image/svg+xml;base64,")
    r = await client.post("/customer/stays/join", json={"code": c["code"].lower()}, headers=me)
    assert r.status_code == 200, r.text
    return r.json()["data"][0], c["code"]


async def test_phone_and_tablet_show_the_same_stay_until_checkout(client, factory, owner_engine, mailbox):
    hotel, gm, tablet, items, stay = await setup(client, factory, owner_engine)
    me = await someone(client, mailbox)
    assert (await client.get("/customer/stays", headers=me)).json()["data"] == []
    mine, used = await join(client, tablet, me)
    assert mine["id"] == stay["id"] and mine["room"] == "101" and mine["state"] == "in_house"
    # A code works once; the tablet shows who joined, by first name only.
    again = await client.post("/customer/stays/join", json={"code": used}, headers=me)
    assert code(again) == "NOT_FOUND"
    phones = (await client.get("/guest/phones", headers=tablet)).json()["data"]
    assert [p["name"] for p in phones] == ["Thabo"]

    base = f"/customer/stays/{mine['id']}"
    menu = (await client.get(f"{base}/menu", headers=me)).json()
    assert menu == (await client.get("/guest/menu", headers=tablet)).json()
    body = {"lines": cart(items), "quoted_total": zar(36000)}
    h = {**me, **idem()}
    first = await client.post(f"{base}/orders", json=body, headers=h)
    assert first.status_code == 201, first.text
    retry = await client.post(f"{base}/orders", json=body, headers=h)
    assert retry.json()["id"] == first.json()["id"]
    r = await client.post("/guest/orders", json=body, headers={**tablet, **idem()})
    assert r.status_code == 201
    # Both orders, the bill and requests are the same on both screens.
    on_phone = (await client.get(f"{base}/orders", headers=me)).json()["data"]
    assert on_phone == (await client.get("/guest/orders", headers=tablet)).json()["data"]
    assert sorted(o["placed_on"] for o in on_phone) == ["phone", "tablet"]
    ask = await client.post(f"{base}/requests", json={"kind": "towels"}, headers={**me, **idem()})
    assert ask.status_code == 201, ask.text
    assert (await client.get("/guest/requests", headers=tablet)).json()["data"][0]["kind"] == "towels"
    staff = (await client.get("/requests", headers=gm)).json()["data"][0]
    assert staff["source"] == "guest" and staff["from_phone"] is True
    assert (await client.get(f"{base}/folio", headers=me)).json() == (
        await client.get("/guest/folio", headers=tablet)
    ).json()
    async with owner_engine.connect() as conn:
        channels = (
            await conn.execute(
                text("SELECT channels FROM app.event_outbox WHERE hotel_id = :h AND type = 'NEW_ORDER'"),
                {"h": hotel.id},
            )
        ).scalars()  # fmt: skip
        assert all(f"hotel:{hotel.id}:room:{hotel.room_ids[0]}" in c for c in channels)

    # Leaving: the phone asks, reception sees it and completes the checkout.
    asked = await client.post(f"{base}/check-out", json={}, headers=me)
    assert asked.json()["check_out_requested_at"]
    row = (await client.get(f"/stays/{mine['id']}", headers=gm)).json()
    assert row["check_out_requested_at"]
    boss = await factory.step_up(hotel, "general_manager", gm)
    for o in on_phone:
        r = await client.post(
            f"/orders/{o['id']}/cancel", json={"reason": "Guest left"}, headers={**boss, **idem()}
        )
        assert r.status_code == 200, r.text
    await set_settings(owner_engine, hotel, checkout_override_allowed=True)
    out = await client.post(
        f"/stays/{mine['id']}/checkout",
        json={"override": True, "override_reason": "Test"},
        headers={**boss, **idem()},
    )
    assert out.status_code == 200, out.text
    assert (await client.get("/customer/stays", headers=me)).json()["data"] == []
    for path in ("orders", "folio", "menu", "requests", "info"):
        assert code(await client.get(f"{base}/{path}", headers=me)) == "NOT_FOUND"
    late = await client.post(f"{base}/orders", json=body, headers={**me, **idem()})
    assert code(late) == "NOT_FOUND"
    # The next guest in the same room starts clean, and the old phone stays out.
    async with owner_engine.begin() as conn:
        await conn.execute(
            text("UPDATE app.rooms SET status = 'available' WHERE id = :r"), {"r": hotel.room_ids[0]}
        )
    nxt = await client.post(
        f"/rooms/{hotel.room_ids[0]}/walk-in",
        json={"guest": {"name": "Next"}, "nights": 1},
        headers={**gm, **idem()},
    )
    assert nxt.status_code in (200, 201), nxt.text
    assert (await client.get("/customer/stays", headers=me)).json()["data"] == []


async def test_a_phone_reaches_only_its_own_stay_and_can_be_removed(client, factory, owner_engine, mailbox):
    _, _, tablet, items, stay = await setup(client, factory, owner_engine)
    me, stranger = await someone(client, mailbox), await someone(client, mailbox, "Other Person")
    mine, _ = await join(client, tablet, me)
    base = f"/customer/stays/{stay['id']}"
    for r in (
        await client.get(f"{base}/folio", headers=stranger),
        await client.post(f"{base}/orders/quote", json={"lines": cart(items)}, headers=stranger),
        await client.post(f"{base}/check-out", json={}, headers=stranger),
    ):
        assert code(r) == "NOT_FOUND"
    # A tablet or staff token is not a traveller, and a traveller is not a tablet.
    assert (await client.get(f"{base}/folio", headers=tablet)).status_code == 401
    assert (await client.get("/guest/folio", headers=me)).status_code == 401
    phone = (await client.get("/guest/phones", headers=tablet)).json()["data"][0]
    assert (await client.delete(f"/guest/phones/{phone['id']}", headers=tablet)).status_code == 204
    assert code(await client.get(f"{base}/folio", headers=me)) == "NOT_FOUND"
    # Guessing codes runs out of tries.
    tries = [
        await client.post("/customer/stays/join", json={"code": "AAAABBBB"}, headers=stranger)
        for _ in range(11)
    ]
    assert code(tries[0]) == "NOT_FOUND" and code(tries[-1]) == "RATE_LIMITED"
    assert mine["booked_by_me"] is False


async def test_an_expired_code_and_a_switched_off_property(client, factory, owner_engine, mailbox):
    hotel, _, tablet, _, stay = await setup(client, factory, owner_engine)
    me = await someone(client, mailbox)
    c = (await client.post("/guest/phone-code", headers=tablet)).json()["code"]
    async with owner_engine.begin() as conn:
        await conn.execute(
            text("UPDATE app.stay_phone_codes SET expires_at = now() WHERE hotel_id = :h"), {"h": hotel.id}
        )
    assert code(await client.post("/customer/stays/join", json={"code": c}, headers=me)) == "NOT_FOUND"
    await join(client, tablet, me)
    await set_settings(owner_engine, hotel, guest_phones_enabled=False)
    assert (await client.get("/customer/stays", headers=me)).json()["data"] == []
    assert code(await client.get(f"/customer/stays/{stay['id']}/menu", headers=me)) == "NOT_FOUND"
    assert code(await client.post("/guest/phone-code", headers=tablet)) == "INVALID_TRANSITION"


async def test_booking_in_the_app_checks_in_through_the_app(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    """Booked on the marketplace: no code needed. The phone asks, reception checks in, then the
    phone orders for the room it was given."""
    _, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await someone(client, mailbox)
    await _book(client, me, slug, 0, 2)
    s = (await client.get("/customer/stays", headers=me)).json()["data"][0]
    assert s["state"] == "upcoming" and s["can_check_in"] and s["booked_by_me"] and s["room"] is None
    base = f"/customer/stays/{s['id']}"
    assert code(await client.get(f"{base}/menu", headers=me)) == "NO_ACTIVE_STAY"
    asked = (await client.post(f"{base}/check-in", json={}, headers=me)).json()
    assert asked["check_in_requested_at"]
    row = (await client.get(f"/stays/{s['id']}", headers=gm)).json()
    assert row["check_in_requested_at"] and row["status"] == "reserved"
    r = await client.post(f"/stays/{s['id']}/check-in", headers={**gm, **idem()})
    assert r.status_code == 200, r.text
    now = (await client.get("/customer/stays", headers=me)).json()["data"][0]
    assert now["state"] == "in_house" and now["room"] and now["ordering_enabled"] is True
    assert (await client.get(f"{base}/menu", headers=me)).status_code == 200
