"""Markets (D102): a country opens step by step, closed -> listing -> live, and goes live only
when every launch check has been confirmed by a named person and its document list is no
longer a draft. Uses Kenya (outside SADC) so South Africa's state, which other tests rely on, is untouched."""

from __future__ import annotations

from sqlalchemy import text

from tests.api.test_admin import platform, step_up
from tests.api.test_room_service import idem

ITEMS = (
    "data_protection",
    "data_location",
    "legal_documents",
    "consumer_law",
    "tax_rules",
    "payment_route",
    "legal_review",
)


async def test_a_country_opens_only_when_its_launch_checks_are_done(client, factory):
    admin = step_up(factory, await platform(factory))
    base = "/admin/markets/KE"
    fresh = (await client.get(base, headers=admin)).json()
    assert fresh["marketplace_status"] == "closed" and fresh["requirements"] == []

    # No document list yet: properties cannot be verified there.
    early = await client.put(f"{base}/status", json={"status": "listing", "reason": "Opening"}, headers=admin)
    assert early.json()["error"]["code"] == "INVALID_TRANSITION"
    added = await client.post(
        f"{base}/requirements",
        json={
            "kind": "business_registration",
            "required": True,
            "label": "Business registration certificate",
        },
        headers=admin,
    )
    assert added.status_code == 200, added.text
    assert added.json()["requirements"][0]["draft"] is True
    dup = await client.post(
        f"{base}/requirements",
        json={"kind": "business_registration", "required": True, "label": "Again"},
        headers=admin,
    )
    assert dup.json()["error"]["code"] == "VALIDATION_FAILED"
    listing = await client.put(
        f"{base}/status", json={"status": "listing", "reason": "Opening"}, headers=admin
    )
    assert listing.json()["marketplace_status"] == "listing"

    refused = await client.put(f"{base}/status", json={"status": "live", "reason": "Launch"}, headers=admin)
    assert refused.json()["error"]["code"] == "INVALID_TRANSITION"
    assert len(refused.json()["error"]["details"]["missing"]) == len(ITEMS) + 1

    no_note = await client.put(f"{base}/checks/data_protection", json={"done": True}, headers=admin)
    assert no_note.json()["error"]["code"] == "REASON_REQUIRED"
    for item in ITEMS:
        r = await client.put(
            f"{base}/checks/{item}", json={"done": True, "note": "Advice on file"}, headers=admin
        )
        assert r.status_code == 200, r.text
    assert (await client.get(base, headers=admin)).json()["live_blockers"] == [
        "Verification document list confirmed (no drafts, at least one required document)"
    ]
    confirmed = await client.post(f"{base}/requirements/confirm", headers=admin)
    assert confirmed.json()["requirements_confirmed"] is True
    live = await client.put(f"{base}/status", json={"status": "live", "reason": "Launch"}, headers=admin)
    assert live.json()["marketplace_status"] == "live", live.text
    assert all(c["checked_by"] == "Platform Admin" for c in live.json()["checklist"])

    # Changing the document list or withdrawing a check pauses booking at once.
    rid = live.json()["requirements"][0]["id"]
    edited = await client.put(
        f"{base}/requirements/{rid}",
        json={"kind": "business_registration", "required": True, "label": "Registration certificate"},
        headers=admin,
    )
    assert (
        edited.json()["marketplace_status"] == "listing" and edited.json()["requirements_confirmed"] is False
    )
    await client.post(f"{base}/requirements/confirm", headers=admin)
    await client.put(f"{base}/status", json={"status": "live", "reason": "Relaunch"}, headers=admin)
    withdrawn = await client.put(f"{base}/checks/payment_route", json={"done": False}, headers=admin)
    assert withdrawn.json()["marketplace_status"] == "listing"

    rows = (await client.get("/admin/markets", headers=admin)).json()["data"]
    assert {r["country"] for r in rows} >= {"ZA", "KE"}


async def test_markets_need_the_countries_permission(client, factory):
    officer = step_up(factory, await platform(factory, "platform_verification_officer"))
    r = await client.get("/admin/markets/ZA", headers=officer)
    assert r.json()["error"]["code"] == "PERMISSION_DENIED"
    hotel = await factory.hotel(rooms=0)
    gm = await factory.auth(hotel, "general_manager")
    assert (await client.get("/admin/markets", headers=gm)).json()["error"]["code"] == "PERMISSION_DENIED"
    admin = await platform(factory)
    assert (await client.get("/admin/markets/XX", headers=admin)).status_code in (400, 404)


async def test_verification_is_refused_where_the_market_is_closed(client, factory, owner_engine):
    hotel = await factory.hotel(rooms=0)
    async with owner_engine.begin() as conn:
        await conn.execute(text("UPDATE app.hotels SET country = 'BW' WHERE id = :h"), {"h": hotel.id})
    gm = await factory.auth(hotel, "general_manager")
    r = await client.post("/listing/verification/submit", headers={**gm, **idem()})
    assert r.json()["error"]["code"] == "INVALID_TRANSITION"
    assert r.json()["error"]["details"]["country"] == "BW"
    assert (await client.get("/listing", headers=gm)).json()["market_status"] == "closed"


SADC = {"AO", "BW", "CD", "KM", "LS", "MG", "MU", "MW", "MZ", "NA", "SC", "SZ", "TZ", "ZA", "ZM", "ZW"}


async def test_every_sadc_country_is_a_market_with_drafts(client, factory, owner_engine):
    """D105: all 16 SADC states exist as markets; only South Africa verifies properties; each
    has a draft document list and the confirmed-in-research levies stay drafts."""
    admin = await platform(factory)
    rows = {r["country"]: r for r in (await client.get("/admin/markets", headers=admin)).json()["data"]}
    assert set(rows) >= SADC
    assert rows["ZA"]["marketplace_status"] == "listing"
    assert all(rows[c]["marketplace_status"] == "closed" for c in SADC - {"ZA", "NA"})
    na = (await client.get("/admin/markets/BW", headers=admin)).json()
    labels = {r["label"] for r in na["requirements"]}
    assert "Tourist Enterprise Licence (category A or B)" in labels and all(
        r["draft"] for r in na["requirements"]
    )
    async with owner_engine.connect() as conn:
        charges = dict(
            (
                await conn.execute(
                    text("SELECT code, draft FROM app.country_charges WHERE country IN ('NA','BW','ZM','MU')")
                )
            ).all()
        )
    assert {"na_tourism_levy", "bw_training_levy", "zm_tourism_levy", "mu_tourist_fee"} <= set(charges)
    assert not any(charges[c] is False for c in ("bw_training_levy", "zm_tourism_levy", "mu_tourist_fee"))
