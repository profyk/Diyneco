"""Availability, rate periods, closures, maintenance blocks, quotes and country charges (D103)."""

from __future__ import annotations

from datetime import date, timedelta

from sqlalchemy import text

from tests.api.test_admin import platform, step_up

TODAY = date.today()


def d(offset: int) -> str:
    return (TODAY + timedelta(days=offset)).isoformat()


async def _night(client, headers, offset: int) -> dict:
    cal = await client.get(f"/availability?from={d(offset)}&to={d(offset)}", headers=headers)
    assert cal.status_code == 200, cal.text
    return cal.json()["room_types"][0]["nights"][0]


async def test_availability_counts_stays_blocks_and_closures(client, factory):
    hotel = await factory.hotel(rooms=3)
    gm = await factory.auth(hotel, "general_manager")
    await factory.stay_with_folio(hotel, 0)  # tonight and tomorrow night
    tonight = await _night(client, gm, 0)
    assert (tonight["rooms"], tonight["booked"], tonight["available"]) == (3, 1, 2)
    assert (await _night(client, gm, 2))["booked"] == 0  # departure day is free

    # A room cannot go out of order under a booked guest.
    clash = await client.post(
        "/inventory/blocks",
        json={"kind": "maintenance", "room_id": str(hotel.room_ids[0]), "starts_on": d(0), "ends_on": d(0)},
        headers=gm,
    )
    assert clash.json()["error"]["code"] == "ROOM_OCCUPIED"
    fix = await client.post(
        "/inventory/blocks",
        json={
            "kind": "maintenance",
            "room_id": str(hotel.room_ids[1]),
            "starts_on": d(0),
            "ends_on": d(1),
            "reason": "Leak",
        },
        headers=gm,
    )
    assert fix.status_code == 201, fix.text
    assert (await _night(client, gm, 0))["available"] == 1

    closed = await client.post(
        "/inventory/blocks",
        json={"kind": "closure", "room_type_id": str(hotel.room_type_id), "starts_on": d(5), "ends_on": d(5)},
        headers=gm,
    )
    assert closed.status_code == 201
    night = await _night(client, gm, 5)
    assert night["closed"] is True and night["available"] == 0
    await client.delete(f"/inventory/blocks/{closed.json()['id']}", headers=gm)
    assert (await _night(client, gm, 5))["available"] == 3

    too_long = await client.get(f"/availability?from={d(0)}&to={d(100)}", headers=gm)
    assert too_long.json()["error"]["code"] == "VALIDATION_FAILED"


async def test_rate_periods_need_step_up_and_drive_the_calendar_and_quotes(client, factory):
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    body = {
        "name": "Peak",
        "starts_on": d(10),
        "ends_on": d(12),
        "rate": {"amount_minor": 200000, "currency": "ZAR"},
    }
    no_step = await client.post("/rates/periods", json=body, headers=gm)
    assert no_step.json()["error"]["code"] == "STEP_UP_REQUIRED"
    gm_s = await factory.step_up(hotel, "general_manager", gm)
    made = await client.post("/rates/periods", json=body, headers=gm_s)
    assert made.status_code == 201, made.text
    # A restriction-only period needs no step-up.
    rule = await client.post(
        "/rates/periods",
        json={"name": "Two nights", "starts_on": d(10), "ends_on": d(10), "min_stay": 2},
        headers=gm,
    )
    assert rule.status_code == 201, rule.text
    night = await _night(client, gm, 11)
    assert night["rate"]["amount_minor"] == 200000 and night["period"] == "Peak"
    assert (await _night(client, gm, 13))["rate"]["amount_minor"] == 150000

    q = await client.post(
        "/pricing/quote",
        json={"room_type_id": str(hotel.room_type_id), "arrival": d(10), "departure": d(11), "adults": 2},
        headers=gm,
    )
    assert q.status_code == 200, q.text
    assert q.json()["bookable"] is False and q.json()["problems"][0]["code"] == "min_stay"
    q = await client.post(
        "/pricing/quote",
        json={"room_type_id": str(hotel.room_type_id), "arrival": d(10), "departure": d(14), "adults": 2},
        headers=gm,
    )
    out = q.json()
    assert out["bookable"] is True and out["available"] == 2
    assert [n["rate"]["amount_minor"] for n in out["nights"]] == [200000, 200000, 200000, 150000]
    assert out["total"]["amount_minor"] == 750000 and out["engine"] == "stay-pricing/1"

    wrong_currency = await client.post(
        "/rates/periods", json={**body, "rate": {"amount_minor": 1, "currency": "USD"}}, headers=gm_s
    )
    assert wrong_currency.json()["error"]["code"] == "AMOUNT_INVALID"
    assert (await client.delete(f"/rates/periods/{made.json()['id']}", headers=gm)).json()["error"][
        "code"
    ] == ("STEP_UP_REQUIRED")
    assert (await client.delete(f"/rates/periods/{made.json()['id']}", headers=gm_s)).status_code == 204


async def test_another_hotel_cannot_touch_blocks_or_periods(client, factory):
    a = await factory.hotel(rooms=1)
    b = await factory.hotel(rooms=1)
    gm_a = await factory.auth(a, "general_manager")
    gm_b = await factory.auth(b, "general_manager")
    blk = await client.post(
        "/inventory/blocks", json={"kind": "closure", "starts_on": d(1), "ends_on": d(1)}, headers=gm_a
    )
    assert (await client.delete(f"/inventory/blocks/{blk.json()['id']}", headers=gm_b)).status_code == 404
    foreign = await client.post(
        "/inventory/blocks",
        json={"kind": "closure", "room_type_id": str(a.room_type_id), "starts_on": d(1), "ends_on": d(1)},
        headers=gm_b,
    )
    assert foreign.status_code == 404
    q = await client.post(
        "/pricing/quote",
        json={"room_type_id": str(a.room_type_id), "arrival": d(1), "departure": d(2), "adults": 1},
        headers=gm_b,
    )
    assert q.status_code == 404
    rec = await factory.auth(a, "receptionist")
    blocked = await client.post(
        "/inventory/blocks", json={"kind": "closure", "starts_on": d(1), "ends_on": d(1)}, headers=rec
    )
    assert blocked.json()["error"]["code"] == "PERMISSION_DENIED"


async def test_country_charges_apply_only_once_confirmed(client, factory, owner_engine):
    hotel = await factory.hotel(rooms=1)
    async with owner_engine.begin() as conn:
        await conn.execute(text("UPDATE app.hotels SET country = 'NA' WHERE id = :h"), {"h": hotel.id})
    gm = await factory.auth(hotel, "general_manager")
    admin = step_up(factory, await platform(factory))
    levy = await client.post(
        "/admin/markets/NA/charges",
        json={
            "code": "na_levy",
            "name": "Tourism levy",
            "kind": "percent",
            "rate_bp": 200,
            "starts_on": d(-1),
        },
        headers=admin,
    )
    assert levy.status_code == 201 and levy.json()["draft"] is True
    body = {"room_type_id": str(hotel.room_type_id), "arrival": d(1), "departure": d(2), "adults": 1}
    assert (await client.post("/pricing/quote", json=body, headers=gm)).json()["charges"] == []
    await client.post(f"/admin/markets/NA/charges/{levy.json()['id']}/confirm", headers=admin)
    out = (await client.post("/pricing/quote", json=body, headers=gm)).json()
    # The test hotel is not VAT-registered: 2 % of R1,500.00 = R30.00.
    assert out["charges"] == [
        {
            "code": "na_levy",
            "name": "Tourism levy",
            "amount": {"amount_minor": 3000, "currency": "ZAR"},
            "collected_for": None,
        }
    ]
    assert out["total"]["amount_minor"] == 153000
    # A confirmed charge is ended, not deleted, so old quotes stay explainable.
    assert (
        await client.delete(f"/admin/markets/NA/charges/{levy.json()['id']}", headers=admin)
    ).status_code == 204
    rows = (await client.get("/admin/markets/NA/charges", headers=admin)).json()["data"]
    assert next(r for r in rows if r["code"] == "na_levy")["ends_on"] is not None
    zw = (await client.get("/admin/markets/ZW/charges", headers=admin)).json()["data"]
    assert zw[0]["code"] == "zw_tourism_levy" and zw[0]["draft"] is True
