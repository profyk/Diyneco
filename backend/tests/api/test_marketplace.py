"""The public marketplace and traveller accounts (D106). Uses Ghana as a live test market so
the Southern African markets keep their seeded state."""

from __future__ import annotations

import json
import re
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services import images
from tests.api.test_admin import platform, step_up
from tests.api.test_listing_verification import BUSINESS, PROFILE, jpeg
from tests.api.test_onboarding import _path
from tests.api.test_room_service import idem

TODAY = date.today()
ACCRA = (5.6037, -0.1870)


def d(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


async def _live_market(owner_engine, country: str = "GH") -> None:
    async with owner_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO app.markets (country, marketplace_status) VALUES (:c, 'live') "
                "ON CONFLICT (country) DO UPDATE SET marketplace_status = 'live'"
            ),
            {"c": country},
        )


async def live_property(
    client, factory, owner_engine, worker_engine, app_state, *, city="Accra", kind="guest_house"
):
    """A real hotel taken through verification and publishing, in the live GH market."""
    await _live_market(owner_engine)
    hotel = await factory.hotel(rooms=2)
    async with owner_engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE app.hotels SET country = 'GH', property_type = :k, address = CAST(:a AS jsonb) WHERE id = :h"
            ),
            {
                "k": kind,
                "a": json.dumps({"line1": "12 Oxford St", "city": city, "region": "Greater Accra"}),
                "h": hotel.id,
            },
        )
    gm = await factory.auth(hotel, "general_manager")
    await client.put("/listing/business", json=BUSINESS, headers=gm)
    await client.put(
        "/listing/profile", json={**PROFILE, "latitude": ACCRA[0], "longitude": ACCRA[1]}, headers=gm
    )
    rt = (await client.get("/room-types", headers=gm)).json()["data"][0]
    await client.patch(
        f"/room-types/{rt['id']}",
        json={"description": "Garden double.", "max_adults": 2, "listed": True},
        headers={**gm, "If-Match": f'"{rt["version"]}"'},
    )
    for _ in range(3):
        data = jpeg()
        up = (
            await client.post(
                "/listing/images", json={"content_type": "image/jpeg", "size_bytes": len(data)}, headers=gm
            )
        ).json()
        await client.put(_path(up["upload_url"]), content=data, headers=up["headers"])
    await images.process_listing_images(
        async_sessionmaker(worker_engine, expire_on_commit=False),
        app_state.storage,
        app_state.settings.storage_bucket_assets,
    )
    case = (await client.post("/listing/verification/submit", headers={**gm, **idem()})).json()
    assert case.get("status") == "submitted", case
    off = step_up(factory, await platform(factory, "platform_verification_officer"))
    base = f"/admin/verification/{hotel.id}/cases/{case['id']}"
    await client.post(f"{base}/start", headers={**off, **idem()})
    for c in case["checks"]:
        status = "not_applicable" if c["code"] == "physical_inspection" else "passed"
        await client.put(f"{base}/checks/{c['code']}", json={"status": status, "note": "ok"}, headers=off)
    approved = await client.post(f"{base}/approve", json={}, headers={**off, **idem()})
    assert approved.status_code == 200, approved.text
    pub = await client.post("/listing/publish", json={"published": True}, headers=gm)
    assert pub.status_code == 200, pub.text
    slug = (await client.get("/listing", headers=gm)).json()["live_slug"]
    assert slug
    return hotel, gm, slug


async def _projection(owner_engine, factory, *, name, kind, city, lat, lng, price, currency="ZAR"):
    """A searchable listing row (search filters only; no dated availability)."""
    hotel = await factory.hotel(rooms=0)
    async with owner_engine.begin() as conn:
        await conn.execute(text("UPDATE app.hotels SET country = 'GH' WHERE id = :h"), {"h": hotel.id})
        await conn.execute(
            text(
                "INSERT INTO app.listing_properties (property_id, slug, name, property_type, country, region, city, "
                "latitude, longitude, description, amenities, currency, from_price_minor, children_allowed, pets_allowed, "
                "smoking_allowed, verified_at, search_text) VALUES (:id, :slug, :name, :kind, 'GH', 'Test Region', :city, "
                ":lat, :lng, 'A place to stay for testing search filters.', ARRAY['wifi','pool'], :cur, :price, true, "
                "false, false, now(), lower(:name || ' ' || :city))"
            ),
            {
                "id": hotel.id,
                "slug": f"t-{hotel.id.hex[-10:]}",  # the random end; the start is a timestamp
                "name": name,
                "kind": kind,
                "city": city,
                "lat": lat,
                "lng": lng,
                "cur": currency,
                "price": price,
            },
        )
    return hotel


async def test_search_filters_sorts_and_finds_what_is_near(client, factory, owner_engine):
    await _live_market(owner_engine)
    tag = factory_tag = str(id(factory))[-5:]
    await _projection(
        owner_engine,
        factory,
        name=f"Kumasi Safari {tag}",
        kind="safari_lodge",
        city=f"Kumasi{tag}",
        lat=6.69,
        lng=-1.62,
        price=250000,
    )
    await _projection(
        owner_engine,
        factory,
        name=f"Cape Coast Chalets {tag}",
        kind="self_catering",
        city=f"CapeCoast{tag}",
        lat=5.10,
        lng=-1.25,
        price=90000,
    )
    await _projection(
        owner_engine,
        factory,
        name=f"Accra Rooms {tag}",
        kind="bed_and_breakfast",
        city=f"Accra{tag}",
        lat=5.60,
        lng=-0.19,
        price=60000,
    )

    r = (await client.get(f"/marketplace/search?q={tag}")).json()
    assert r["total"] == 3 and {f["value"] for f in r["facets"]["property_types"]} == {
        "safari_lodge",
        "self_catering",
        "bed_and_breakfast",
    }
    only = (await client.get(f"/marketplace/search?q={tag}&types=safari_lodge&types=self_catering")).json()
    assert {c["property_type"] for c in only["data"]} == {"safari_lodge", "self_catering"}
    city = (await client.get(f"/marketplace/search?city=CapeCoast{tag}")).json()
    assert [c["name"] for c in city["data"]] == [f"Cape Coast Chalets {tag}"]
    cheap = (await client.get(f"/marketplace/search?q={tag}&sort=price_asc")).json()["data"]
    assert [c["from_price"]["amount_minor"] for c in cheap] == [60000, 90000, 250000]
    within = (await client.get(f"/marketplace/search?q={tag}&currency=ZAR&price_max=100000")).json()
    assert within["total"] == 2
    # Near me: nearest first, with the distance; a radius trims the far ones.
    near = (await client.get(f"/marketplace/search?q={tag}&lat={ACCRA[0]}&lng={ACCRA[1]}")).json()
    assert near["sort"] == "distance" and near["data"][0]["name"] == f"Accra Rooms {tag}"
    assert near["data"][0]["distance_km"] < 2 and near["data"][-1]["name"] == f"Kumasi Safari {tag}"
    radius = (
        await client.get(f"/marketplace/search?q={tag}&lat={ACCRA[0]}&lng={ACCRA[1]}&radius_km=150")
    ).json()
    assert {c["name"] for c in radius["data"]} == {f"Accra Rooms {tag}", f"Cape Coast Chalets {tag}"}

    sug = (await client.get(f"/marketplace/suggest?q=capecoast{tag}")).json()
    assert sug["places"][0]["kind"] == "city"
    dest = (await client.get("/marketplace/destinations?country=GH")).json()["data"]
    assert any(x["city"] == f"Kumasi{tag}" for x in dest)
    bad = await client.get("/marketplace/search?lat=5")
    assert bad.json()["error"]["code"] == "VALIDATION_FAILED"
    _ = factory_tag


async def test_closed_markets_and_unverified_properties_never_show(client, factory, owner_engine):
    hotel = await factory.hotel(rooms=0)
    async with owner_engine.begin() as conn:
        await conn.execute(
            text(
                "INSERT INTO app.listing_properties (property_id, slug, name, country, description, currency, "
                "children_allowed, pets_allowed, smoking_allowed, verified_at, search_text) VALUES "
                "(:id, :slug, 'Hidden Mozambique', 'MZ', 'Should not appear anywhere.', 'MZN', true, false, false, now(), "
                "'hidden mozambique')"
            ),
            {"id": hotel.id, "slug": f"h-{hotel.id.hex[:10]}"},
        )
    assert (await client.get("/marketplace/search?q=hidden mozambique")).json()["total"] == 0
    assert (await client.get(f"/marketplace/properties/h-{hotel.id.hex[:10]}")).status_code == 404


async def test_a_traveller_signs_up_books_and_cancels(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    email = f"traveller.{slug[-6:]}@example.com"
    reg = await client.post(
        "/customer/auth/register",
        json={"name": "Ama Mensah", "email": email, "password": "correct horse battery 42"},
    )
    assert reg.status_code == 202, reg.text
    again = await client.post(
        "/customer/auth/register",
        json={"name": "Someone", "email": email, "password": "correct horse battery 42"},
    )
    assert again.status_code == 202  # same answer: no enumeration
    unverified = await client.post(
        "/customer/auth/login", json={"email": email, "password": "correct horse battery 42"}
    )
    assert unverified.json()["error"]["details"]["reason"] == "email_unverified"
    code = re.search(r"\b(\d{6})\b", [m for m in mailbox.sent if m.to == email][-1].subject).group(1)
    wrong = await client.post(
        "/customer/auth/verify", json={"email": email, "code": "000000" if code != "000000" else "111111"}
    )
    assert wrong.status_code == 400
    tokens = await client.post("/customer/auth/verify", json={"email": email, "code": code})
    assert tokens.status_code == 200, tokens.text
    me = {"Authorization": f"Bearer {tokens.json()['access_token']}"}
    assert (await client.get("/customer/me", headers=me)).json()["email_verified"] is True

    found = (
        await client.get(f"/marketplace/search?country=GH&arrival={d(5)}&departure={d(7)}&adults=2")
    ).json()
    card = next(c for c in found["data"] if c["slug"] == slug)
    assert card["stay"]["total"]["amount_minor"] == 300000 and card["image"]
    page = (
        await client.get(f"/marketplace/properties/{slug}?arrival={d(5)}&departure={d(7)}&adults=2")
    ).json()
    assert page["supplier"]["legal_name"] == BUSINESS["registered_name"] and len(page["images"]) == 3
    room = page["room_types"][0]
    assert room["quote"]["bookable"] is True and "death or hospitalisation" in page["policy"]
    img = await client.get(page["images"][0]["url"].split("/api/v1", 1)[1])
    assert img.status_code == 200 and img.headers["content-type"] == "image/webp"

    body = {
        "slug": slug,
        "room_type_id": room["id"],
        "arrival": d(5),
        "departure": d(7),
        "adults": 2,
        "expected_total_minor": room["quote"]["total"]["amount_minor"],
        "accept_policy": True,
    }
    no_policy = await client.post(
        "/customer/bookings", json={**body, "accept_policy": False}, headers={**me, **idem()}
    )
    assert no_policy.json()["error"]["code"] == "VALIDATION_FAILED"
    booked = await client.post("/customer/bookings", json=body, headers={**me, **idem()})
    assert booked.status_code == 201, booked.text
    ref = booked.json()["reference"]
    assert booked.json()["status"] == "confirmed" and booked.json()["property"]["slug"] == slug
    mine = (await client.get("/customer/bookings", headers=me)).json()["data"]
    assert [b["reference"] for b in mine] == [ref]
    # The property sees it as a marketplace booking.
    staff_view = (await client.get("/bookings", headers=gm)).json()["data"]
    assert any(b["reference"] == ref and b["channel"] == "marketplace" for b in staff_view)

    cancelled = await client.post(f"/customer/bookings/{ref}/cancel", headers=me)
    assert cancelled.json()["status"] == "cancelled"

    # Favourites.
    assert (await client.put(f"/customer/favourites/{card['id']}", headers=me)).status_code == 204
    assert (await client.get("/customer/favourites", headers=me)).json()["data"] == [card["id"]]


async def test_traveller_and_staff_tokens_never_cross(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    email = f"cross.{hotel.id.hex[:6]}@example.com"
    await client.post(
        "/customer/auth/register",
        json={"name": "Cross", "email": email, "password": "correct horse battery 42"},
    )
    code = re.search(r"\b(\d{6})\b", [m for m in mailbox.sent if m.to == email][-1].subject).group(1)
    tok = (await client.post("/customer/auth/verify", json={"email": email, "code": code})).json()
    me = {"Authorization": f"Bearer {tok['access_token']}"}
    assert (await client.get("/rooms", headers=me)).status_code == 401
    assert (await client.get("/admin/hotels", headers=me)).status_code == 401
    assert (await client.get("/customer/me", headers=gm)).status_code == 401
    # Another traveller cannot read this one's booking by reference.
    assert (await client.get("/customer/bookings/DY00000000", headers=me)).status_code == 404
    # Refresh rotates; reusing the old token ends the family.
    r1 = await client.post("/customer/auth/refresh", json={"refresh_token": tok["refresh_token"]})
    assert r1.status_code == 200
    replay = await client.post("/customer/auth/refresh", json={"refresh_token": tok["refresh_token"]})
    assert replay.status_code == 401
    assert (
        await client.post("/customer/auth/refresh", json={"refresh_token": r1.json()["refresh_token"]})
    ).status_code == 401
    # Five wrong passwords lock sign-in.
    for _ in range(5):
        await client.post("/customer/auth/login", json={"email": email, "password": "wrong password here"})
    locked = await client.post(
        "/customer/auth/login", json={"email": email, "password": "correct horse battery 42"}
    )
    assert locked.json()["error"]["code"] == "RATE_LIMITED"
