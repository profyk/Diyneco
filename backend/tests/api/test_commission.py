"""Commission, the accommodation dashboard, promotions and marketplace figures (D110)."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services import commission
from tests.api.test_admin import platform, step_up
from tests.api.test_care import _book, traveller
from tests.api.test_marketplace import live_property

TODAY = date.today()


def test_breakdown_takes_commission_on_accommodation_without_vat_or_levies():
    snap = {
        "total_minor": 117300,
        "vat_minor": 15000,
        "accommodation_minor": 115000,
        "accommodation_vat_minor": 15000,
        "charges": [{"amount_minor": 2300}],
    }
    b = commission.breakdown(snap, 1500)
    assert b == {
        "gross_minor": 117300,
        "vat_minor": 15000,
        "levies_minor": 2300,
        "base_minor": 100000,
        "rate_bp": 1500,
        "commission_minor": 15000,
        "proceeds_minor": 102300,
    }


async def _check_out(owner_engine, reference: str) -> None:
    async with owner_engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE app.stays SET status = 'checked_out', checked_out_at = now() "
                "WHERE id = (SELECT stay_id FROM app.bookings WHERE reference = :r)"
            ),
            {"r": reference},
        )


async def test_completed_marketplace_stays_accrue_commission_once(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"comm.{slug[-6:]}@example.com")
    first = await _book(client, me, slug, 3, 5)
    await _check_out(owner_engine, first["reference"])
    maker = async_sessionmaker(worker_engine, expire_on_commit=False)
    assert await commission.accrue_completed(maker) >= 1
    await commission.accrue_completed(maker)  # idempotent
    month = (TODAY + timedelta(days=5)).replace(day=1).isoformat()
    fin = await factory.auth(hotel, "finance_manager")
    st = (await client.get(f"/reports/commission?month={month}", headers=fin)).json()
    line = next(x for x in st["lines"] if x["reference"] == first["reference"])
    # Not VAT-registered: base = R3,000.00; 15 % default = R450.00; proceeds R2,550.00.
    assert (
        line["rate_bp"] == 1500
        and line["commission"]["amount_minor"] == 45000
        and line["proceeds"]["amount_minor"] == 255000
    )
    async with owner_engine.connect() as conn:
        status = (
            await conn.execute(
                text("SELECT status FROM app.bookings WHERE reference = :r"), {"r": first["reference"]}
            )
        ).scalar_one()
        accruals = (
            await conn.execute(
                text(
                    "SELECT count(*) FROM app.commission_entries e JOIN app.bookings b ON b.id = e.booking_id WHERE b.reference = :r"
                ),
                {"r": first["reference"]},
            )
        ).scalar_one()
    assert status == "completed" and accruals == 1

    # A property rule beats the default.
    billing = step_up(factory, await platform(factory))
    rule = await client.post(
        "/admin/commission/rules",
        json={
            "scope": "property",
            "scope_key": str(hotel.id),
            "rate_bp": 1000,
            "starts_on": (TODAY - timedelta(days=1)).isoformat(),
        },
        headers=billing,
    )
    assert rule.status_code == 201, rule.text
    second = await _book(client, me, slug, 8, 10)
    await _check_out(owner_engine, second["reference"])
    await commission.accrue_completed(maker)
    month2 = (TODAY + timedelta(days=10)).replace(day=1).isoformat()
    st2 = (await client.get(f"/reports/commission?month={month2}", headers=fin)).json()
    assert next(x for x in st2["lines"] if x["reference"] == second["reference"])["rate_bp"] == 1000

    # Diyneco-wide figures count days in UTC (they span every country's time zone).
    utc_today = datetime.now(UTC).date().isoformat()
    figures = (
        await client.get(
            f"/admin/marketplace/metrics?from={utc_today}&to={utc_today}",
            headers=await platform(factory),
        )
    ).json()
    row = next(r for r in figures["by_currency"] if r["currency"] == "ZAR")
    assert row["bookings"] >= 2 and row["cash_held_by_diyneco"]["amount_minor"] == 0
    # Finance permissions: a receptionist cannot read the statement.
    rec = await factory.auth(hotel, "receptionist")
    assert (await client.get(f"/reports/commission?month={month}", headers=rec)).json()["error"][
        "code"
    ] == "PERMISSION_DENIED"


async def test_promotions_are_sponsored_and_never_for_unverified_properties(
    client, factory, owner_engine, worker_engine, app_state
):
    hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    other = await factory.hotel(rooms=0)
    admin = step_up(factory, await platform(factory))
    body = {
        "starts_on": TODAY.isoformat(),
        "ends_on": (TODAY + timedelta(days=7)).isoformat(),
        "price": {"amount_minor": 50000, "currency": "ZAR"},
    }
    refused = await client.post(
        "/admin/promotions", json={**body, "property_id": str(other.id)}, headers=admin
    )
    assert refused.json()["error"]["code"] == "INVALID_TRANSITION"
    made = await client.post("/admin/promotions", json={**body, "property_id": str(hotel.id)}, headers=admin)
    assert made.status_code == 201, made.text
    featured = (await client.get("/marketplace/featured")).json()["data"]
    assert any(c["slug"] == slug and c["sponsored"] for c in featured)
    card = next(
        c for c in (await client.get("/marketplace/search?country=GH")).json()["data"] if c["slug"] == slug
    )
    assert card["sponsored"] is True
    await client.delete(f"/admin/promotions/{made.json()['id']}", headers=admin)
    assert not any(c["slug"] == slug for c in (await client.get("/marketplace/featured")).json()["data"])


async def test_accommodation_dashboard(client, factory):
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    await factory.stay_with_folio(hotel, 0)  # tonight and tomorrow night
    k = (
        await client.get(
            f"/reports/accommodation?from={TODAY.isoformat()}&to={(TODAY + timedelta(days=1)).isoformat()}",
            headers=gm,
        )
    ).json()
    assert k["rooms"] == 2 and k["available_room_nights"] == 4 and k["occupied_room_nights"] == 2
    assert k["occupancy_pct"] == 50.0
    bad = await client.get(
        f"/reports/accommodation?from={TODAY.isoformat()}&to={(TODAY - timedelta(days=1)).isoformat()}",
        headers=gm,
    )
    assert bad.json()["error"]["code"] == "VALIDATION_FAILED"
