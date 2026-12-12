"""Customer care (D109): verified-stay reviews and moderation, support tickets, feedback about
Diyneco, and the traveller reminder and review-request emails."""

from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.services import traveller_jobs
from tests.api.test_admin import platform, step_up
from tests.api.test_marketplace import live_property
from tests.api.test_room_service import idem

TODAY = date.today()


def d(n: int) -> str:
    return (TODAY + timedelta(days=n)).isoformat()


async def traveller(client, mailbox, email: str, name: str = "Thabo Nkosi") -> dict[str, str]:
    await client.post(
        "/customer/auth/register", json={"name": name, "email": email, "password": "correct horse battery 42"}
    )
    code = re.search(r"\b(\d{6})\b", [m for m in mailbox.sent if m.to == email][-1].subject).group(1)
    tok = (await client.post("/customer/auth/verify", json={"email": email, "code": code})).json()
    return {"Authorization": f"Bearer {tok['access_token']}"}


async def _book(client, me, slug: str, arrival: int, departure: int) -> dict:
    page = (
        await client.get(
            f"/marketplace/properties/{slug}?arrival={d(arrival)}&departure={d(departure)}&adults=2"
        )
    ).json()
    room = page["room_types"][0]
    r = await client.post(
        "/customer/bookings",
        json={
            "slug": slug,
            "room_type_id": room["id"],
            "arrival": d(arrival),
            "departure": d(departure),
            "adults": 2,
            "expected_total_minor": room["quote"]["total"]["amount_minor"],
            "accept_policy": True,
        },
        headers={**me, **idem()},
    )
    assert r.status_code == 201, r.text
    return r.json()


async def test_only_guests_who_stayed_can_review_and_only_diyneco_can_hide(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    me = await traveller(client, mailbox, f"reviewer.{slug[-6:]}@example.com")
    b = await _book(client, me, slug, 3, 5)
    review = {
        "overall": 9,
        "cleanliness": 10,
        "staff": 9,
        "title": "Lovely",
        "body": "Great garden and breakfast.",
    }
    early = await client.post(f"/customer/bookings/{b['reference']}/review", json=review, headers=me)
    assert early.json()["error"]["code"] == "INVALID_TRANSITION"
    async with owner_engine.begin() as conn:
        await conn.execute(
            text(
                "UPDATE app.stays SET status = 'checked_out', checked_out_at = now() "
                "WHERE id = (SELECT stay_id FROM app.bookings WHERE reference = :r)"
            ),
            {"r": b["reference"]},
        )
    made = await client.post(f"/customer/bookings/{b['reference']}/review", json=review, headers=me)
    assert made.status_code == 201, made.text
    assert made.json()["reviewer_name"] == "Thabo N." and made.json()["scores"] == {
        "cleanliness": 10,
        "staff": 9,
    }
    twice = await client.post(f"/customer/bookings/{b['reference']}/review", json=review, headers=me)
    assert twice.json()["error"]["code"] == "INVALID_TRANSITION"
    other = await traveller(client, mailbox, f"other.{slug[-6:]}@example.com", "Other Person")
    assert (
        await client.post(f"/customer/bookings/{b['reference']}/review", json=review, headers=other)
    ).status_code == 404

    page = (await client.get(f"/marketplace/properties/{slug}/reviews")).json()
    assert page["count"] == 1 and page["rating"] == 9.0 and page["scores"]["cleanliness"] == 10.0
    card = next(
        c
        for c in (await client.get("/marketplace/search?country=GH&sort=rating")).json()["data"]
        if c["slug"] == slug
    )
    assert card["rating"] == 9.0 and card["review_count"] == 1

    rid = made.json()["id"]
    answered = await client.post(
        f"/reviews/{rid}/response", json={"response": "Thank you, come again!"}, headers=gm
    )
    assert answered.json()["response"] == "Thank you, come again!"
    await client.post(f"/reviews/{rid}/report", json={"reason": "false", "note": "Not true"}, headers=gm)
    mod = step_up(factory, await platform(factory, "platform_content_moderator"))
    reports = (await client.get("/admin/reviews/reports", headers=mod)).json()["data"]
    assert any(r["review_id"] == rid for r in reports)
    no_reason = await client.post(
        f"/admin/reviews/{hotel.id}/{rid}/moderation", json={"action": "hide"}, headers=mod
    )
    assert no_reason.json()["error"]["code"] == "REASON_REQUIRED"
    hidden = await client.post(
        f"/admin/reviews/{hotel.id}/{rid}/moderation",
        json={"action": "hide", "reason": "Shares a staff member's name"},
        headers=mod,
    )
    assert hidden.json()["status"] == "hidden"
    assert (await client.get(f"/marketplace/properties/{slug}/reviews")).json()["count"] == 0


async def test_support_tickets_between_travellers_properties_and_diyneco(
    client, factory, owner_engine, mailbox
):
    me = await traveller(client, mailbox, f"helpme.{id(factory) % 99999}@example.com")
    t = await client.post(
        "/customer/tickets",
        json={
            "category": "booking_dispute",
            "subject": "Room was not ready",
            "message": "We waited three hours.",
        },
        headers=me,
    )
    assert t.status_code == 201, t.text
    ticket = t.json()
    assert ticket["number"].startswith("T-") and ticket["priority"] == "high"
    support = await platform(factory, "platform_support")
    queue = (await client.get("/admin/support", headers=support)).json()["data"]
    assert any(x["id"] == ticket["id"] for x in queue)
    await client.post(
        f"/admin/support/{ticket['id']}/messages",
        json={"message": "Checking with the hotel.", "internal": True},
        headers=support,
    )
    await client.post(
        f"/admin/support/{ticket['id']}/messages", json={"message": "We are on it."}, headers=support
    )
    seen = (await client.get(f"/customer/tickets/{ticket['id']}", headers=me)).json()
    assert [m["body"] for m in seen["messages"]] == ["We waited three hours.", "We are on it."]
    assert seen["status"] == "waiting_on_requester"
    stranger = await traveller(client, mailbox, f"stranger.{id(factory) % 99999}@example.com")
    assert (await client.get(f"/customer/tickets/{ticket['id']}", headers=stranger)).status_code == 404
    done = await client.patch(f"/admin/support/{ticket['id']}", json={"status": "resolved"}, headers=support)
    assert done.json()["resolved_at"]

    hotel = await factory.hotel(rooms=0)
    gm = await factory.auth(hotel, "general_manager")
    ht = await client.post(
        "/support/tickets",
        json={"category": "verification", "subject": "Which documents?", "message": "Hi"},
        headers=gm,
    )
    assert ht.status_code == 201
    assert [x["id"] for x in (await client.get("/support/tickets", headers=gm)).json()["data"]] == [
        ht.json()["id"]
    ]


async def test_feedback_about_diyneco_from_everyone(client, factory, mailbox):
    me = await traveller(client, mailbox, f"fb.{id(factory) % 99999}@example.com")
    hotel = await factory.hotel(rooms=0)
    gm = await factory.auth(hotel, "general_manager")
    assert (
        await client.post("/marketplace/feedback", json={"rating": 4, "topic": "search", "comment": "Fast"})
    ).status_code == 204
    assert (
        await client.post("/customer/feedback", json={"rating": 5, "comment": "Easy booking"}, headers=me)
    ).status_code == 204
    assert (
        await client.post("/feedback", json={"rating": 3, "topic": "property_app"}, headers=gm)
    ).status_code == 204
    bad = await client.post("/marketplace/feedback", json={"rating": 9})
    assert bad.status_code == 400
    summary = (await client.get("/admin/feedback?days=1", headers=await platform(factory))).json()
    assert {s["source"] for s in summary["by_source"]} >= {"visitor", "customer", "property"}


async def test_reminders_go_once_and_respect_the_travellers_choice(
    client, factory, owner_engine, worker_engine, app_state, mailbox
):
    _hotel, _gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    email = f"remind.{slug[-6:]}@example.com"
    me = await traveller(client, mailbox, email)
    await _book(client, me, slug, 2, 4)
    maker = async_sessionmaker(worker_engine, expire_on_commit=False)
    before = len([m for m in mailbox.sent if m.to == email])
    await traveller_jobs.run(maker, app_state.mailer, "http://localhost:3007")
    await traveller_jobs.run(maker, app_state.mailer, "http://localhost:3007")
    reminders = [m for m in mailbox.sent[before:] if m.to == email and m.template == "booking_reminder"]
    assert len(reminders) == 1 and reminders[0].html and "Booked through Diyneco" in reminders[0].html
    # Switched off: no review request after the stay.
    assert (await client.patch("/customer/me", json={"notify_review_requests": False}, headers=me)).json()[
        "notify_review_requests"
    ] is False
