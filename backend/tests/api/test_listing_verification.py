"""Marketplace listing and verification (D99): a property fills in its listing and documents,
Diyneco staff verify it, and only then can it appear in the public projection. Covers the case
state machine, attribution, document checks, tenant isolation, permissions and moderation."""

from __future__ import annotations

import io

from PIL import Image
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services import images
from tests.api.test_admin import platform, step_up
from tests.api.test_onboarding import _path
from tests.api.test_room_service import idem

PDF = b"%PDF-1.4\n1 0 obj << >> endobj\ntrailer << >>\n%%EOF\n"
REQUIRED_ZA = (
    "business_registration",
    "representative_identity",
    "proof_of_authority",
    "proof_of_address",
    "bank_confirmation",
)
BUSINESS = {
    "registered_name": "Seaview Hospitality (Pty) Ltd",
    "trading_name": "Seaview Lodge",
    "registration_number": "2019/123456/07",
    "business_type": "private_company",
    "business_email": "accounts@seaview.example",
    "rep_name": "Thandi Mokoena",
    "rep_position": "Director",
    "rep_phone": "+27821234567",
    "rep_id_number": "8001015009087",
}
PROFILE = {
    "headline": "Quiet lodge above the bay",
    "description": "Twelve rooms with sea views, a pool and breakfast on the deck every morning.",
    "amenities": ["Wi-Fi", "Pool", "Breakfast", "pool"],
    "check_in_from": "14:00",
    "check_out_until": "10:00",
    "latitude": -34.0,
    "longitude": 23.05,
}


def jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (900, 600), (20, 120, 180)).save(buf, "JPEG")
    return buf.getvalue()


async def _upload_doc(client, headers, kind: str, data: bytes = PDF, content_type: str = "application/pdf"):
    start = await client.post(
        "/listing/documents",
        json={
            "kind": kind,
            "file_name": f"{kind}.pdf",
            "content_type": content_type,
            "size_bytes": len(data),
        },
        headers=headers,
    )
    assert start.status_code == 201, start.text
    up = start.json()
    put = await client.put(_path(up["upload_url"]), content=data, headers=up["headers"])
    assert put.status_code == 204, put.text
    return await client.post(f"/listing/documents/{up['document']['id']}/confirm", headers=headers)


async def ready_hotel(client, factory, owner_engine, worker_engine, app_state):
    """A hotel with everything a submission needs, as its General Manager would enter it."""
    hotel = await factory.hotel(rooms=2)
    gm = await factory.auth(hotel, "general_manager")
    async with owner_engine.begin() as conn:
        await conn.execute(
            text("UPDATE app.hotels SET address = CAST(:a AS jsonb), property_type = 'lodge' WHERE id = :h"),
            {"a": '{"line1": "4 Bay Road", "city": "Knysna", "region": "Western Cape"}', "h": hotel.id},
        )
    assert (await client.put("/listing/business", json=BUSINESS, headers=gm)).status_code == 200
    profile = await client.put("/listing/profile", json=PROFILE, headers=gm)
    assert profile.status_code == 200, profile.text
    assert profile.json()["amenities"] == ["breakfast", "pool", "wi-fi"]
    types = (await client.get("/room-types", headers=gm)).json()["data"]
    rt = types[0]
    patched = await client.patch(
        f"/room-types/{rt['id']}",
        json={
            "description": "Sea-facing double with a balcony.",
            "max_adults": 2,
            "max_children": 1,
            "beds": [{"kind": "queen", "count": 1}],
            "listed": True,
        },
        headers={**gm, "If-Match": f'"{rt["version"]}"'},
    )
    assert patched.status_code == 200, patched.text
    assert patched.json()["listed"] is True and patched.json()["beds"] == [{"kind": "queen", "count": 1}]
    for area in ("property", "room", "pool"):
        data = jpeg()
        start = await client.post(
            "/listing/images",
            json={"content_type": "image/jpeg", "size_bytes": len(data), "area": area},
            headers=gm,
        )
        assert start.status_code == 201, start.text
        up = start.json()
        assert (
            await client.put(_path(up["upload_url"]), content=data, headers=up["headers"])
        ).status_code == 204
    maker = async_sessionmaker(worker_engine, expire_on_commit=False)
    assert (
        await images.process_listing_images(
            maker, app_state.storage, app_state.settings.storage_bucket_assets
        )
        >= 3
    )
    for kind in REQUIRED_ZA:
        confirmed = await _upload_doc(client, gm, kind)
        assert confirmed.status_code == 200, confirmed.text
        assert confirmed.json()["state"] == "uploaded" and confirmed.json()["scan_status"] == "not_scanned"
    return hotel, gm


async def test_a_property_is_verified_published_and_moderated(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    hotel, gm = await ready_hotel(client, factory, owner_engine, worker_engine, app_state)
    overview = (await client.get("/listing", headers=gm)).json()
    assert all(i["done"] for i in overview["readiness"]), overview["readiness"]
    assert overview["case"] is None and overview["live"] is False
    assert overview["business"]["has_rep_id_number"] is True and "rep_id_number" not in overview["business"]

    # Not verified: publishing is refused.
    refused = await client.post("/listing/publish", json={"published": True}, headers=gm)
    assert refused.json()["error"]["code"] == "INVALID_TRANSITION"

    submitted = await client.post("/listing/verification/submit", headers={**gm, **idem()})
    assert submitted.status_code == 200, submitted.text
    case = submitted.json()
    assert case["status"] == "submitted" and len(case["checks"]) == 9
    again = await client.post("/listing/verification/submit", headers={**gm, **idem()})
    assert again.json()["error"]["code"] == "INVALID_TRANSITION"

    officer = await platform(factory, "platform_verification_officer")
    queue = (await client.get("/admin/verification", headers=officer)).json()["data"]
    row = next(r for r in queue if r["hotel_id"] == str(hotel.id))
    assert row["status"] == "submitted" and row["checks_total"] == 9
    base = f"/admin/verification/{hotel.id}"
    off = step_up(factory, officer)

    # Decisions need step-up.
    no_step = await client.post(f"{base}/cases/{case['id']}/start", headers={**officer, **idem()})
    assert no_step.json()["error"]["code"] == "STEP_UP_REQUIRED"
    started = await client.post(f"{base}/cases/{case['id']}/start", headers={**off, **idem()})
    assert started.json()["status"] == "under_review"

    early = await client.post(f"{base}/cases/{case['id']}/approve", json={}, headers={**off, **idem()})
    assert early.json()["error"]["code"] == "INVALID_TRANSITION"
    assert "Business identity" in early.json()["error"]["details"]["missing"]

    detail = (await client.get(f"{base}/cases/{case['id']}", headers=officer)).json()
    assert detail["score"] == 0 and detail["business"]["registered_name"] == BUSINESS["registered_name"]
    assert len(detail["images"]) == 3 and all(i["processed"] for i in detail["images"])
    revealed = await client.post(f"{base}/id-number", headers=off)
    assert revealed.json()["id_number"] == BUSINESS["rep_id_number"]

    # A failed check needs a reason; a business-identity check can never be "not applicable".
    bad = await client.put(
        f"{base}/cases/{case['id']}/checks/address", json={"status": "failed"}, headers=off
    )
    assert bad.json()["error"]["code"] == "REASON_REQUIRED"
    na = await client.put(
        f"{base}/cases/{case['id']}/checks/business_identity", json={"status": "not_applicable"}, headers=off
    )
    assert na.json()["error"]["code"] == "VALIDATION_FAILED"
    for check in detail["checks"]:
        status = "not_applicable" if check["code"] == "physical_inspection" else "passed"
        r = await client.put(
            f"{base}/cases/{case['id']}/checks/{check['code']}",
            json={"status": status, "note": "ok"},
            headers=off,
        )
        assert r.status_code == 200, r.text
    still = await client.post(f"{base}/cases/{case['id']}/approve", json={}, headers={**off, **idem()})
    assert any("Document not accepted" in m for m in still.json()["error"]["details"]["missing"])
    for doc in detail["documents"]:
        reviewed = await client.post(
            f"{base}/documents/{doc['id']}/review", json={"decision": "accepted"}, headers=off
        )
        assert reviewed.json()["review_status"] == "accepted"
    approved = await client.post(f"{base}/cases/{case['id']}/approve", json={}, headers={**off, **idem()})
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "approved" and approved.json()["reverify_on"]

    detail = (await client.get(f"{base}/cases/{case['id']}", headers=officer)).json()
    assert detail["score"] == 100 and detail["case"]["decided_by"] == "Platform Admin"
    actions = [e["action"] for e in detail["events"]]
    assert actions[0] == "submitted" and actions[-1] == "approved" and "review_started" in actions
    assert all(e["actor"] for e in detail["events"])

    # Approved but not yet published: not public.
    async with owner_engine.connect() as conn:
        count = "SELECT count(*) FROM app.listing_properties WHERE property_id = :h"
        assert (await conn.execute(text(count), {"h": hotel.id})).scalar_one() == 0
    published = await client.post("/listing/publish", json={"published": True}, headers=gm)
    assert published.status_code == 200 and published.json()["published"] is True
    async with owner_engine.connect() as conn:
        row = (
            (
                await conn.execute(
                    text("SELECT * FROM app.listing_properties WHERE property_id = :h"), {"h": hotel.id}
                )
            )
            .mappings()
            .one()
        )
    assert row["city"] == "Knysna" and row["from_price_minor"] == 150000 and row["inspected"] is False
    # ECTA s43: the supplier's legal identity is public; the representative is not.
    assert row["legal_name"] == BUSINESS["registered_name"]
    assert row["registration_number"] == BUSINESS["registration_number"]
    assert len(row["images"]) == 3 and row["room_types"][0]["max_adults"] == 2
    public = " ".join(str(v) for v in row.values())
    for secret in (BUSINESS["rep_name"], BUSINESS["rep_id_number"], BUSINESS["business_email"], "Director"):
        assert secret not in public
    assert (await client.get("/listing", headers=gm)).json()["live"] is True

    # Content moderation hides it without touching verification; a moderator cannot decide cases.
    moderator = step_up(factory, await platform(factory, "platform_content_moderator"))
    hidden = await client.post(
        f"{base}/listing/moderation",
        json={"action": "suspend", "reason": "Misleading photos"},
        headers=moderator,
    )
    assert hidden.json()["moderation_status"] == "suspended"
    async with owner_engine.connect() as conn:
        assert (await conn.execute(text(count), {"h": hotel.id})).scalar_one() == 0
    cannot = await client.post(
        f"{base}/cases/{case['id']}/reopen", json={"reason": "look again"}, headers={**moderator, **idem()}
    )
    assert cannot.json()["error"]["code"] == "PERMISSION_DENIED"
    await client.post(f"{base}/listing/moderation", json={"action": "restore"}, headers=moderator)
    async with owner_engine.connect() as conn:
        assert (await conn.execute(text(count), {"h": hotel.id})).scalar_one() == 1

    # A new registered business means a new review, and the listing comes down meanwhile.
    changed = await client.put(
        "/listing/business", json={**BUSINESS, "registered_name": "New Owner (Pty) Ltd"}, headers=gm
    )
    assert changed.status_code == 200
    assert (await client.get("/listing", headers=gm)).json()["case"]["status"] == "under_review"
    async with owner_engine.connect() as conn:
        assert (await conn.execute(text(count), {"h": hotel.id})).scalar_one() == 0
        audit = (
            (
                await conn.execute(
                    text(
                        "SELECT action FROM app.audit_logs WHERE hotel_id = :h AND action LIKE 'verification.%' "
                        "ORDER BY created_at"
                    ),
                    {"h": hotel.id},
                )
            )
            .scalars()
            .all()
        )
    assert "verification.approved" in audit and "verification.id_number_view" in audit
    assert any(m.subject.endswith("is verified on Diyneco") for m in mailbox.sent)


async def test_submission_lists_what_is_missing(client, factory, owner_engine):
    hotel = await factory.hotel(rooms=1)
    gm = await factory.auth(hotel, "general_manager")
    r = await client.post("/listing/verification/submit", headers={**gm, **idem()})
    assert r.status_code == 400
    fields = {f["field"] for f in r.json()["error"]["details"]["fields"]}
    assert fields == {"business", "representative", "address", "description", "rooms", "photos", "documents"}
    reqs = (await client.get("/listing", headers=gm)).json()["requirements"]
    assert {q["kind"] for q in reqs if q["required"]} == set(REQUIRED_ZA)
    async with owner_engine.connect() as conn:
        zw = (
            (
                await conn.execute(
                    text("SELECT label FROM app.verification_requirements WHERE country = 'ZW' AND required")
                )
            )
            .scalars()
            .all()
        )
    assert "Zimbabwe Tourism Authority registration certificate" in zw


async def test_a_company_needs_a_registration_number(client, factory):
    hotel = await factory.hotel(rooms=0)
    gm = await factory.auth(hotel, "general_manager")
    body = {**BUSINESS, "registration_number": None}
    r = await client.put("/listing/business", json=body, headers=gm)
    assert r.json()["error"]["code"] == "VALIDATION_FAILED"
    sole = await client.put(
        "/listing/business", json={**body, "business_type": "sole_proprietor"}, headers=gm
    )
    assert sole.status_code == 200


async def test_a_document_must_be_what_it_claims(client, factory):
    hotel = await factory.hotel(rooms=0)
    gm = await factory.auth(hotel, "general_manager")
    fake = await _upload_doc(client, gm, "proof_of_address", b"<html><script>alert(1)</script></html>")
    assert fake.status_code == 400 and "not the type it claims" in fake.json()["error"]["message"]
    wrong_type = await client.post(
        "/listing/documents",
        json={
            "kind": "other",
            "file_name": "x.exe",
            "content_type": "application/x-msdownload",
            "size_bytes": 10,
        },
        headers=gm,
    )
    assert wrong_type.json()["error"]["code"] == "VALIDATION_FAILED"
    too_big = await client.post(
        "/listing/documents",
        json={
            "kind": "other",
            "file_name": "x.pdf",
            "content_type": "application/pdf",
            "size_bytes": 11_000_000,
        },
        headers=gm,
    )
    assert too_big.json()["error"]["code"] == "VALIDATION_FAILED"
    docs = (await client.get("/listing/documents", headers=gm)).json()["data"]
    assert docs == []
    good = await _upload_doc(client, gm, "proof_of_address")
    newer = await _upload_doc(client, gm, "proof_of_address")
    current = (await client.get("/listing/documents", headers=gm)).json()["data"]
    assert [d["id"] for d in current] == [newer.json()["id"]]
    history = (await client.get("/listing/documents?history=true", headers=gm)).json()["data"]
    assert {good.json()["id"], newer.json()["id"]} <= {d["id"] for d in history}


async def test_another_hotel_cannot_see_documents_or_the_listing(client, factory):
    a = await factory.hotel(rooms=0)
    b = await factory.hotel(rooms=0)
    gm_a = await factory.auth(a, "general_manager")
    gm_b = await factory.auth(b, "general_manager")
    doc = (await _upload_doc(client, gm_a, "proof_of_address")).json()
    assert (await client.get(f"/listing/documents/{doc['id']}/download", headers=gm_a)).status_code == 200
    assert (await client.get(f"/listing/documents/{doc['id']}/download", headers=gm_b)).status_code == 404
    assert (await client.post(f"/listing/documents/{doc['id']}/confirm", headers=gm_b)).status_code == 404
    # Staff without listing.manage cannot reach the listing at all.
    rec = await factory.auth(a, "receptionist")
    assert (await client.get("/listing", headers=rec)).json()["error"]["code"] == "PERMISSION_DENIED"
    # Hotel accounts cannot use the verification desk.
    assert (await client.get("/admin/verification", headers=gm_a)).json()["error"][
        "code"
    ] == "PERMISSION_DENIED"


async def test_a_rejected_property_can_apply_again(client, factory, owner_engine, worker_engine, app_state):
    hotel, gm = await ready_hotel(client, factory, owner_engine, worker_engine, app_state)
    case = (await client.post("/listing/verification/submit", headers={**gm, **idem()})).json()
    off = step_up(factory, await platform(factory, "platform_operations_admin"))
    base = f"/admin/verification/{hotel.id}/cases/{case['id']}"
    asked = await client.post(
        f"{base}/request-info",
        json={"reason": "Bank letter is older than 3 months"},
        headers={**off, **idem()},
    )
    assert asked.json()["status"] == "more_info_required"
    seen = (await client.get("/listing", headers=gm)).json()["case"]
    assert seen["info_requested"] == "Bank letter is older than 3 months"
    resent = await client.post("/listing/verification/submit", headers={**gm, **idem()})
    assert resent.json()["status"] == "submitted"
    no_reason = await client.post(f"{base}/reject", json={"reason": ""}, headers={**off, **idem()})
    assert no_reason.status_code == 400
    rejected = await client.post(
        f"{base}/reject", json={"reason": "Address does not exist"}, headers={**off, **idem()}
    )
    assert rejected.json()["status"] == "rejected"
    seen = (await client.get("/listing", headers=gm)).json()["case"]
    assert seen["status"] == "rejected" and seen["decision_reason"] == "Address does not exist"
    fresh = await client.post("/listing/verification/submit", headers={**gm, **idem()})
    assert fresh.json()["status"] == "submitted" and fresh.json()["id"] != case["id"]


async def test_verification_events_are_append_only(api_engine):
    async with api_engine.connect() as conn:
        grants = (
            await conn.execute(
                text("SELECT has_table_privilege('diyneco_api', 'app.verification_events', 'UPDATE')")
            )
        ).scalar_one()
    assert grants is False


async def test_sa_id_numbers_pass_card_screening_but_card_numbers_do_not(client, factory):
    """D100: an SA ID number is a 13-digit Luhn number; only identity fields accept that shape."""
    hotel = await factory.hotel(rooms=0)
    gm = await factory.auth(hotel, "general_manager")
    ok = await client.put("/listing/business", json=BUSINESS, headers=gm)
    assert ok.status_code == 200, ok.text
    for card in ("4111111111111111", "4222222222222"):
        r = await client.put("/listing/business", json={**BUSINESS, "rep_id_number": card}, headers=gm)
        assert r.json()["error"]["code"] == "CARD_DATA_REJECTED", card
    # The same SA ID-shaped number in any other field is still screened.
    r = await client.put("/listing/business", json={**BUSINESS, "tax_number": "8001015009087"}, headers=gm)
    assert r.json()["error"]["code"] == "CARD_DATA_REJECTED"
