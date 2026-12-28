"""Travellers signing in through Supabase Auth (D122) and their notifications (D123)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.integrations import supabase_auth
from app.realtime.bus import EventBus
from app.services.traveller_push import sender
from app.worker import drain_once
from tests.api.test_guest_phones import code, join, someone
from tests.api.test_ordering import cart, idem, setup, zar

FORM = {"name": "Naledi Dube", "phone": "+27821234567", "country": "ZA", "language": "pt"}


class FakeSupabase:
    """Answers like GET /auth/v1/user and DELETE /auth/v1/admin/users/{id}."""

    def __init__(self) -> None:
        self.users: dict[str, dict] = {}
        self.deleted: list[str] = []
        self.down = False

    def user(self, email: str, *, confirmed: bool = True, **extra) -> str:
        token = f"token-{uuid.uuid4()}"
        self.users[token] = {
            "id": str(uuid.uuid4()),
            "email": email,
            "email_confirmed_at": "2026-12-24T10:00:00Z" if confirmed else None,
            "user_metadata": {"full_name": "Naledi D", "email_verified": True},
            **extra,
        }
        return token

    async def call(self, settings, method, path, key, bearer) -> httpx.Response:
        if self.down:
            return httpx.Response(503)
        if method == "DELETE":
            assert key == bearer == "service-role"
            self.deleted.append(path.rsplit("/", 1)[-1])
            return httpx.Response(200, json={})
        assert key == "publishable"
        found = self.users.get(bearer)
        return httpx.Response(200, json=found) if found else httpx.Response(401, json={})


@pytest.fixture
def supabase(monkeypatch, settings):
    fake = FakeSupabase()

    async def call(*a):
        r = await fake.call(*a)
        if r.status_code >= 500:
            raise supabase_auth.AppError("SERVICE_UNAVAILABLE")
        return r

    monkeypatch.setattr(supabase_auth, "_call", call)
    monkeypatch.setattr(settings, "supabase_url", "https://ref.supabase.co")
    monkeypatch.setattr(settings, "supabase_publishable_key", "publishable")
    monkeypatch.setattr(settings, "supabase_service_role_key", "service-role")
    monkeypatch.setattr(settings, "traveller_google_enabled", True)
    return fake


def mail() -> str:
    return f"sb.{uuid.uuid4().hex[:10]}@example.com"


async def enter(client, token, **extra):
    return await client.post("/customer/auth/supabase", json={"access_token": token, **extra})


def bearer(r) -> dict[str, str]:
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def test_without_supabase_the_built_in_sign_in_is_offered(client):
    assert (await client.get("/customer/auth/options")).json() == {"supabase": None}
    assert code(await enter(client, "x" * 30)) == "NOT_FOUND"


async def test_a_new_traveller_signs_in_and_fills_in_the_form(client, supabase):
    options = (await client.get("/customer/auth/options")).json()["supabase"]
    assert options == {
        "url": "https://ref.supabase.co",
        "publishable_key": "publishable",
        "google": True,
        "apple": False,
    }
    assert "service-role" not in json.dumps(options)
    email = mail()
    token = supabase.user(email)
    r = await enter(client, token)
    me = bearer(r)
    c = r.json()["customer"]
    assert (c["email"], c["name"], c["profile_complete"]) == (email, "Naledi D", False)
    assert code(await client.put("/customer/me/profile", json={**FORM, "phone": "082"}, headers=me)) == (
        "VALIDATION_FAILED"
    )
    # Marketing needs the wording they agreed to, and is off unless they choose it.
    asked = await client.put("/customer/me/profile", json={**FORM, "marketing_opt_in": True}, headers=me)
    assert code(asked) == "VALIDATION_FAILED"
    done = (await client.put("/customer/me/profile", json=FORM, headers=me)).json()
    assert done["profile_complete"] and done["name"] == "Naledi Dube" and not done["marketing_opt_in"]
    # Signing in again finds the same person and keeps what they wrote.
    again = (await enter(client, token)).json()["customer"]
    assert again["id"] == c["id"] and again["name"] == "Naledi Dube" and again["profile_complete"]


async def test_only_a_confirmed_address_known_to_supabase_gets_in(client, supabase):
    assert code(await enter(client, "made-up-token-that-is-long")) == "UNAUTHENTICATED"
    r = await enter(client, supabase.user(mail(), confirmed=False))  # user_metadata claims it is verified
    assert r.json()["error"]["details"]["reason"] == "email_unverified"
    assert code(await enter(client, supabase.user(mail(), is_anonymous=True))) == "UNAUTHENTICATED"
    supabase.down = True
    assert code(await enter(client, "x" * 30)) == "SERVICE_UNAVAILABLE"


async def test_the_built_in_sign_in_is_closed_where_supabase_is_used(client, supabase):
    body = {"email": mail(), "password": "correct horse battery 42"}
    for path, b in (
        ("login", body),
        ("register", {**body, "name": "X"}),
        ("forgot", {"email": body["email"]}),
        ("verify", {"email": body["email"], "code": "123456"}),
    ):
        assert code(await client.post(f"/customer/auth/{path}", json=b)) == "NOT_FOUND"


async def test_an_address_someone_else_typed_but_never_confirmed_is_not_shared(
    client, owner_engine, app_state, settings, monkeypatch, supabase
):
    """Someone signs up with a stranger's address and waits. The real owner must not end up in an
    account whose password the other one knows."""
    email = mail()
    monkeypatch.setattr(settings, "supabase_publishable_key", None)
    await client.post(
        "/customer/auth/register",
        json={"name": "Not Me", "email": email, "password": "correct horse battery 42"},
    )
    monkeypatch.setattr(settings, "supabase_publishable_key", "publishable")
    bearer(await enter(client, supabase.user(email)))
    async with owner_engine.connect() as conn:
        row = (
            await conn.execute(
                text("SELECT password_hash, auth_user_id FROM app.customers WHERE email = :e"), {"e": email}
            )
        ).one()
    assert row.password_hash is None and row.auth_user_id is not None


async def test_a_new_password_signs_out_everywhere_else_and_deleting_removes_the_sign_in(client, supabase):
    token = supabase.user(mail())
    old = bearer(await enter(client, token))
    new = bearer(await enter(client, token, end_other_sessions=True))
    assert code(await client.get("/customer/me", headers=old)) == "UNAUTHENTICATED"
    supabase.down = True
    assert code(await client.delete("/customer/me", headers=new)) == "SERVICE_UNAVAILABLE"
    supabase.down = False
    assert (await client.get("/customer/me", headers=new)).status_code == 200  # nothing half-deleted
    assert (await client.delete("/customer/me", headers=new)).status_code == 204
    assert supabase.deleted == [supabase.users[token]["id"]]
    assert code(await client.get("/customer/me", headers=new)) == "UNAUTHENTICATED"


# --- Notifications -------------------------------------------------------------------------


class Expo:
    def __init__(self) -> None:
        self.sent: list[dict] = []
        self.answer = {"status": "ok"}
        self.receipt = {"status": "ok"}
        self.broken = False

    def client(self) -> httpx.AsyncClient:
        def handle(request: httpx.Request) -> httpx.Response:
            if self.broken:
                return httpx.Response(502)
            body = json.loads(request.content)
            if request.url.path.endswith("getReceipts"):
                return httpx.Response(200, json={"data": {i: self.receipt for i in body["ids"]}})
            self.sent += body
            return httpx.Response(
                200, json={"data": [{**self.answer, "id": str(uuid.uuid4())} for _ in body]}
            )

        return httpx.AsyncClient(transport=httpx.MockTransport(handle))


def phone() -> str:
    return f"ExponentPushToken[{uuid.uuid4().hex}]"


async def drain(sm) -> None:
    while await drain_once(sm, EventBus()):
        pass


async def test_order_news_reaches_the_phone_that_ordered_and_nobody_else(
    client, factory, owner_engine, worker_engine, mailbox
):
    sm = async_sessionmaker(worker_engine, expire_on_commit=False)
    hotel, gm, tablet, items, _ = await setup(client, factory, owner_engine)
    gm = await factory.step_up(hotel, "general_manager", gm)  # cancelling an order asks for it
    await drain(sm)  # the check-in was announced before anyone linked a phone
    me, other = await someone(client, mailbox), await someone(client, mailbox, "Zola Mbeki")
    mine, _ = await join(client, tablet, me)
    to, elsewhere = phone(), phone()
    bad = await client.put("/customer/push-devices", json={"token": "abc" * 9, "platform": "ios"}, headers=me)
    assert code(bad) == "VALIDATION_FAILED"
    for token, who in ((to, me), (elsewhere, other)):
        r = await client.put(
            "/customer/push-devices", json={"token": token, "platform": "android"}, headers=who
        )
        assert r.status_code == 204, r.text
    body = {"lines": cart(items), "quoted_total": zar(36000)}
    order = await client.post(f"/customer/stays/{mine['id']}/orders", json=body, headers={**me, **idem()})
    assert order.status_code == 201, order.text
    r = await client.post(
        f"/orders/{order.json()['id']}/cancel", json={"reason": "Kitchen closed"}, headers={**gm, **idem()}
    )
    assert r.status_code == 200, r.text
    await drain(sm)
    await drain(sm)  # a second look tells nobody twice
    inbox = (await client.get("/customer/notifications", headers=me)).json()
    assert [n["kind"] for n in inbox["data"]] == ["order_cancelled"] and inbox["unread"] == 1
    assert (await client.get("/customer/notifications", headers=other)).json()["data"] == []

    expo = Expo()
    async with expo.client() as http:
        now = datetime.now(UTC) + timedelta(seconds=5)
        await sender.send_due(sm, http, None, now)
        got = [m for m in expo.sent if m["to"] in (to, elsewhere)]
        assert [m["to"] for m in got] == [to]
        assert got[0]["data"]["link"] == "/my-stay"
        shown = got[0]["title"] + got[0]["body"]
        assert "101" not in shown and "360" not in shown  # a locked screen shows no room or amount
        await sender.send_due(sm, http, None, now + timedelta(hours=1))
        assert len([m for m in expo.sent if m["to"] == to]) == 1
        # Later the receipt says the app was removed: that phone is dropped.
        expo.receipt = {"status": "error", "details": {"error": "DeviceNotRegistered"}}
        await sender.read_receipts(sm, http, None, now + timedelta(minutes=20))
    async with owner_engine.connect() as conn:
        gone = await conn.execute(
            text("SELECT disabled_at FROM app.customer_push_devices WHERE token = :t"), {"t": to}
        )
        assert gone.scalar_one() is not None
    assert (await client.post("/customer/notifications/read", headers=me)).status_code == 204
    assert (await client.get("/customer/notifications", headers=me)).json()["unread"] == 0


async def test_signing_out_or_switching_off_stops_the_phone(client, owner_engine, worker_engine, mailbox):
    from app.services.traveller_push.inbox import notify

    sm = async_sessionmaker(worker_engine, expire_on_commit=False)

    async def queued(who_id: str) -> int:
        async with sm() as s, s.begin():
            await notify(s, uuid.UUID(who_id), "support_reply", key=str(uuid.uuid4()), link="/account")
        async with owner_engine.connect() as conn:
            q = text(
                "SELECT count(*) FROM app.customer_push_deliveries d JOIN app.customer_notifications n "
                "ON n.id = d.notification_id WHERE n.customer_id = :c"
            )
            return (await conn.execute(q, {"c": who_id})).scalar_one()

    me = await someone(client, mailbox)
    my_id = (await client.get("/customer/me", headers=me)).json()["id"]
    device = {"token": phone(), "platform": "ios"}
    await client.put("/customer/push-devices", json=device, headers=me)
    assert await queued(my_id) == 1
    await client.patch("/customer/me", json={"notify_push": False}, headers=me)
    assert await queued(my_id) == 1
    await client.patch("/customer/me", json={"notify_push": True}, headers=me)
    # The next person to sign in on this phone gets it; the first one's news stays off it.
    other = await someone(client, mailbox, "Zola Mbeki")
    await client.put("/customer/push-devices", json=device, headers=other)
    assert await queued(my_id) == 0
    other_id = (await client.get("/customer/me", headers=other)).json()["id"]
    assert await queued(other_id) == 1
    assert (await client.post("/customer/auth/logout", headers=other)).status_code == 204
    assert await queued(other_id) == 1


async def test_a_push_service_that_is_down_is_tried_again_then_given_up(
    client, owner_engine, worker_engine, mailbox
):
    from app.services.traveller_push.inbox import notify

    sm = async_sessionmaker(worker_engine, expire_on_commit=False)
    me = await someone(client, mailbox)
    my_id = uuid.UUID((await client.get("/customer/me", headers=me)).json()["id"])
    token = phone()
    await client.put("/customer/push-devices", json={"token": token, "platform": "ios"}, headers=me)
    async with sm() as s, s.begin():
        await notify(s, my_id, "support_reply", key="once", link="/account")
    expo, now = Expo(), datetime.now(UTC) + timedelta(seconds=5)
    expo.broken = True
    async with expo.client() as http:
        await sender.send_due(sm, http, None, now)
        expo.broken = False
        await sender.send_due(sm, http, None, now + timedelta(seconds=30))
        assert not [m for m in expo.sent if m["to"] == token]  # waits before trying again
        await sender.send_due(sm, http, None, now + timedelta(minutes=3))
        assert len([m for m in expo.sent if m["to"] == token]) == 1
