"""Guests pay online into the property's own provider account (D121). Stitch is a stand-in that
answers like its published schema, so these tests cover our side of the conversation."""

from __future__ import annotations

import base64
import json
import time
import uuid

import httpx
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.billing.providers import sign_svix
from app.payments import registry
from app.payments.stitch import StitchAccount
from app.schemas import online_payments as schemas
from app.services.online_payments import jobs
from tests.api.test_admin import platform, step_up
from tests.api.test_booking_payments import _online
from tests.api.test_care import traveller
from tests.api.test_gratuity import include
from tests.api.test_guest_phones import join, someone
from tests.api.test_marketplace import live_property
from tests.api.test_ordering import cart, idem, setup, zar
from tests.restaurant.test_service import place
from tests.restaurant.test_table_orders import token

HOOK = "whsec_" + base64.b64encode(b"made up for these tests").decode()
KEYS = {
    "client_id": "test-abc",
    "client_secret": "s3cret-value",
    "merchant_id": "mer_1",
    "webhook_secret": HOOK,
}


def code(r) -> str:
    return r.json()["error"]["code"]


class FakeStitch:
    def __init__(self) -> None:
        self.asked: dict[str, dict] = {}
        self.state: dict[str, str] = {}
        self.refunds: dict[str, dict] = {}  # by nonce
        self.refund_state = "RefundSubmitted"
        self.refuse_keys = self.down = False

    def answer(self, url: str, kw: dict) -> httpx.Response:
        if self.down:
            raise httpx.ConnectError("down")
        if "data" in kw:  # the token request
            if self.refuse_keys:
                return httpx.Response(401, json={})
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        q, v = kw["json"]["query"], kw["json"]["variables"]
        if "clientPaymentInitiationRequestCreate" in q:
            ref = f"payreq_{uuid.uuid4().hex}"
            self.asked[ref], self.state[ref] = v["input"], "PaymentInitiationRequestPending"
            made = {"id": ref, "url": f"https://secure.stitch.money/connect/payment-request/{ref}"}
            data = {"clientPaymentInitiationRequestCreate": {"paymentInitiationRequest": made}}
        elif "clientPaymentInitiationRequestCancel" in q:
            self.state[v["input"]["requestId"]] = "PaymentInitiationRequestCancelled"
            data = {"clientPaymentInitiationRequestCancel": {"__typename": "X"}}
        elif "clientRefundInitiate" in q:
            made = self.refunds.setdefault(
                v["input"]["nonce"], {**v["input"], "id": f"ref_{uuid.uuid4().hex}"}
            )
            data = {"clientRefundInitiate": {"refund": {"id": made["id"]}}}
        elif "RefundStatus" in q:
            data = {"node": {"status": {"__typename": self.refund_state}}}
        else:
            ref = v["id"]
            state = {"__typename": self.state[ref]}
            data = {"node": {"id": ref, "amount": self.asked[ref]["amount"], "state": state}}
        return httpx.Response(200, json={"data": data})

    def paid(self, ref: str | None = None) -> None:
        for r in [ref] if ref else list(self.state):
            self.state[r] = "PaymentInitiationRequestCompleted"


@pytest.fixture
def stitch(monkeypatch) -> FakeStitch:
    fake = FakeStitch()

    async def _post(_self, url, **kw):
        return fake.answer(url, kw)

    monkeypatch.setattr(StitchAccount, "_post", _post)
    return fake


async def connect(client, factory, hotel, provider="stitch", **extra):
    """Only the owner or a hotel admin may connect an account."""
    owner = await factory.step_up(hotel, "hotel_owner", await factory.auth(hotel, "hotel_owner"))
    body = {
        "provider": provider,
        "methods": ["eft", "card"] if provider == "stitch" else ["test"],
        "credentials": KEYS if provider == "stitch" else {},
        **extra,
    }
    r = await client.put("/online-payments/setup", json=body, headers=owner)
    assert r.status_code == 200, r.text
    return owner, r.json()["connection"]


async def worker(app_state, worker_engine, owner_engine) -> None:
    async with owner_engine.begin() as conn:
        for q in (
            "UPDATE app.guest_payments SET next_check_at = now()",
            "UPDATE app.booking_payment_attempts SET next_check_at = now()",
            "UPDATE app.guest_refunds SET next_try_at = now()",
        ):
            await conn.execute(text(q))
    await jobs.run(app_state, async_sessionmaker(worker_engine, expire_on_commit=False), limit=500)


async def stay_with_bill(client, factory, owner_engine, mailbox):
    """A guest with a phone and one R360 order on the room's bill."""
    hotel, gm, tablet, items, stay = await setup(client, factory, owner_engine)
    me = await someone(client, mailbox)
    mine, _ = await join(client, tablet, me)
    r = await client.post(
        "/guest/orders", json={"lines": cart(items), "quoted_total": zar(36000)}, headers={**tablet, **idem()}
    )
    assert r.status_code == 201, r.text
    async with owner_engine.connect() as conn:
        due = (
            -1 * 0
            + (
                await conn.execute(
                    text(
                        "SELECT coalesce(sum(e.amount_minor), 0) FROM app.folio_entries e "
                        "JOIN app.folios f ON f.id = e.folio_id WHERE f.stay_id = :s AND e.entry_type <> 'tip'"
                    ),
                    {"s": stay["id"]},
                )
            ).scalar_one()
        )
    return hotel, gm, me, f"/customer/stays/{mine['id']}", int(due)


async def balance(client, me, base) -> int:
    return (await client.get(f"{base}/pay", headers=me)).json()["due"]["amount_minor"]


# --- Connecting -----------------------------------------------------------------------------


async def test_connecting_checks_the_keys_and_never_shows_them(client, factory, owner_engine, stitch):
    hotel = await factory.hotel()
    gm = await factory.auth(hotel, "hotel_owner")
    r = (await client.get("/online-payments/setup", headers=gm)).json()
    offered = {p["name"]: p for p in r["providers"]}
    assert offered["stitch"]["available"] and r["connection"] is None
    body = {"provider": "stitch", "methods": ["eft"], "credentials": KEYS}
    assert code(await client.put("/online-payments/setup", json=body, headers=gm)) == "STEP_UP_REQUIRED"
    desk = await factory.auth(hotel, "general_manager")
    assert code(await client.get("/online-payments/setup", headers=desk)) == "PERMISSION_DENIED"
    owner = await factory.step_up(hotel, "hotel_owner", gm)
    stitch.refuse_keys = True
    assert code(await client.put("/online-payments/setup", json=body, headers=owner)) == "VALIDATION_FAILED"
    stitch.refuse_keys = False
    no_account = {**body, "credentials": {"client_id": "test-abc", "client_secret": "x"}}
    r = await client.put("/online-payments/setup", json=no_account, headers=owner)
    assert code(r) == "VALIDATION_FAILED"
    _, c = await connect(client, factory, hotel)
    assert c["test_mode"] is True  # recognised from the client ID, whatever the form said
    assert c["credentials"]["client_secret"] is True and c["credentials"]["client_id"] == "test-abc"
    shown = (await client.get("/online-payments/setup", headers=gm)).text
    assert "s3cret" not in shown and HOOK not in shown
    async with owner_engine.connect() as conn:
        raw = (
            await conn.execute(
                text("SELECT credentials_enc FROM app.payment_connections WHERE id = :i"), {"i": c["id"]}
            )
        ).scalar_one()
    assert b"s3cret" not in bytes(raw)
    # An empty secret keeps the stored one; another property sees nothing of this.
    kept = {**body, "credentials": {**KEYS, "client_secret": "", "webhook_secret": ""}}
    r = await client.put("/online-payments/setup", json=kept, headers=owner)
    assert r.status_code == 200 and r.json()["connection"]["id"] == c["id"]
    other = await factory.auth(await factory.hotel(), "hotel_owner")
    assert (await client.get("/online-payments/setup", headers=other)).json()["connection"] is None


async def test_no_card_details_are_ever_accepted(client, factory, owner_engine, mailbox, stitch):
    """The guest types a card on the provider's page only: no field for one exists, and sending
    one anyway is refused before it is read."""
    for name in dir(schemas):
        fields = getattr(getattr(schemas, name), "model_fields", {})
        assert not {f for f in fields if any(w in f for w in ("card", "cvv", "cvc", "pan", "expiry"))}
    for p in registry.PLUGINS.values():
        assert not [f.key for f in p.fields if "card" in f.key or "cvv" in f.key]
    hotel, _gm, me, base, _due = await stay_with_bill(client, factory, owner_engine, mailbox)
    await connect(client, factory, hotel)
    for sent in ({"card_number": "4111111111111111"}, {"cvv": "123"}, {"note": "4111 1111 1111 1111"}):
        r = await client.post(f"{base}/pay", json=sent, headers={**me, **idem()})
        assert 400 <= r.status_code < 500, r.text
        assert "4111" not in r.text
    assert stitch.asked == {}


# --- A hotel bill ---------------------------------------------------------------------------


async def test_a_guest_pays_the_hotel_bill_in_parts_with_a_tip(
    client, factory, owner_engine, mailbox, stitch, app_state, worker_engine
):
    hotel, gm, me, base, due = await stay_with_bill(client, factory, owner_engine, mailbox)
    assert (await client.get(f"{base}/pay", headers=me)).json()["available"] is False
    await connect(client, factory, hotel)
    options = (await client.get(f"{base}/pay", headers=me)).json()
    assert options["available"] and options["provider"] == "Stitch" and options["due"] == zar(due)
    too_much = {"amount": zar(due + 1)}
    assert code(await client.post(f"{base}/pay", json=too_much, headers={**me, **idem()})) == "AMOUNT_INVALID"
    key = idem()
    body = {"amount": zar(10000), "tip": zar(2000)}
    r = await client.post(f"{base}/pay", json=body, headers={**me, **key})
    assert r.status_code == 201, r.text
    p = r.json()
    assert (await client.post(f"{base}/pay", json=body, headers={**me, **key})).json() == p
    assert p["checkout_url"].startswith("https://secure.stitch.money/") and p["total"] == zar(12000)
    (ref, asked) = next(iter(stitch.asked.items()))
    assert len(stitch.asked) == 1 and asked["amount"] == {"quantity": "120.00", "currency": "ZAR"}
    assert asked["merchantId"] == "mer_1" and asked["externalReference"] == p["id"]
    # Coming back without paying changes nothing, and nobody else can look.
    assert (await client.get(f"/customer/payments/{p['id']}", headers=me)).json()["status"] == "pending"
    stranger = await someone(client, mailbox, "Other Person")
    assert code(await client.get(f"/customer/payments/{p['id']}", headers=stranger)) == "NOT_FOUND"
    assert await balance(client, me, base) == due
    stitch.paid(ref)
    done = (await client.get(f"/customer/payments/{p['id']}", headers=me)).json()
    assert done["status"] == "succeeded" and done["applied"] == zar(12000) and done["refunded"] == zar(0)
    assert await balance(client, me, base) == due - 10000  # the tip never pays the bill
    # Hearing it again, from anyone, does not count it twice.
    await client.get(f"/customer/payments/{p['id']}", headers=me)
    await worker(app_state, worker_engine, owner_engine)
    assert await balance(client, me, base) == due - 10000
    row = (await client.get("/online-payments", headers=gm)).json()["data"][0]
    assert row["applied"] == zar(10000) and row["tip_applied"] == zar(2000) and row["guest"] == "Thabo Nkosi"


async def test_the_worker_finds_a_payment_when_the_guest_never_comes_back(
    client, factory, owner_engine, mailbox, stitch, app_state, worker_engine
):
    hotel, _gm, me, base, _due = await stay_with_bill(client, factory, owner_engine, mailbox)
    owner, _ = await connect(client, factory, hotel)
    await client.post(f"{base}/pay", json={}, headers={**me, **idem()})
    stitch.paid()
    stitch.down = True
    await worker(app_state, worker_engine, owner_engine)
    setup_ = (await client.get("/online-payments/setup", headers=owner)).json()
    assert setup_["connection"]["last_problem"]  # the property can see the provider is out
    stitch.down = False
    await worker(app_state, worker_engine, owner_engine)
    assert await balance(client, me, base) == 0


async def test_two_guests_paying_the_same_bill_get_the_second_payment_back(
    client, factory, owner_engine, mailbox, stitch, app_state, worker_engine
):
    hotel, gm, tablet, items, stay = await setup(client, factory, owner_engine)
    a, b = await someone(client, mailbox), await someone(client, mailbox, "Anna Botha")
    await join(client, tablet, a)
    await join(client, tablet, b)
    r = await client.post(
        "/guest/orders", json={"lines": cart(items), "quoted_total": zar(36000)}, headers={**tablet, **idem()}
    )
    assert r.status_code == 201
    await connect(client, factory, hotel)
    base = f"/customer/stays/{stay['id']}"
    due = await balance(client, a, base)
    first = (await client.post(f"{base}/pay", json={}, headers={**a, **idem()})).json()
    second = (await client.post(f"{base}/pay", json={"tip": zar(500)}, headers={**b, **idem()})).json()
    stitch.paid()
    await client.get(f"/customer/payments/{first['id']}", headers=a)
    late = (await client.get(f"/customer/payments/{second['id']}", headers=b)).json()
    # Everything comes back, the tip too: it was meant for a bill that was already settled.
    assert late["applied"] == zar(0) and late["refunded"] == zar(due + 500)
    assert await balance(client, a, base) == 0
    await worker(app_state, worker_engine, owner_engine)  # sends it
    await worker(app_state, worker_engine, owner_engine)  # still on its way
    sent = list(stitch.refunds.values())
    assert len(sent) == 1 and sent[0]["amount"]["quantity"] == f"{(due + 500) / 100:.2f}"
    stitch.refund_state = "RefundCompleted"
    await worker(app_state, worker_engine, owner_engine)
    r = (await client.get("/online-payments/refunds", headers=gm)).json()["data"][0]
    assert r["status"] == "succeeded" and r["kind"] == "not_needed"


async def test_a_new_checkout_replaces_the_guests_open_one(client, factory, owner_engine, mailbox, stitch):
    hotel, _gm, me, base, due = await stay_with_bill(client, factory, owner_engine, mailbox)
    owner, _ = await connect(client, factory, hotel)
    one = (await client.post(f"{base}/pay", json={"amount": zar(100)}, headers={**me, **idem()})).json()
    two = (await client.post(f"{base}/pay", json={}, headers={**me, **idem()})).json()
    assert (await client.get(f"/customer/payments/{one['id']}", headers=me)).json()["status"] == "cancelled"
    # The account cannot be removed while a payment is open.
    assert code(await client.delete("/online-payments/setup", headers=owner)) == "INVALID_TRANSITION"
    stitch.paid(list(stitch.asked)[1])
    # Paid already, but the guest opens the bill again: never a second charge.
    r = await client.post(f"{base}/pay", json={"amount": zar(100)}, headers={**me, **idem()})
    assert r.status_code >= 400 and len(stitch.asked) == 2
    assert (await client.get(f"/customer/payments/{two['id']}", headers=me)).json()["applied"] == zar(due)
    r = await client.delete("/online-payments/setup", headers=owner)
    assert r.status_code == 200 and r.json()["connection"] is None


# --- Refunds --------------------------------------------------------------------------------


async def test_a_staff_refund_needs_two_people_and_reopens_the_balance(
    client, factory, owner_engine, mailbox, stitch, app_state, worker_engine
):
    hotel, gm, me, base, due = await stay_with_bill(client, factory, owner_engine, mailbox)
    await connect(client, factory, hotel)
    sure = await factory.step_up(hotel, "general_manager", gm)
    p = (await client.post(f"{base}/pay", json={}, headers={**me, **idem()})).json()
    stitch.paid()
    await client.get(f"/customer/payments/{p['id']}", headers=me)
    url = f"/online-payments/{p['id']}/refunds"
    desk = await factory.auth(hotel, "receptionist")
    ask = {"amount": zar(5000), "reason": "Cold food"}
    r = await client.post(url, json=ask, headers={**gm, **idem()})
    assert r.status_code == 201, r.text
    refund = r.json()
    too_much = {"amount": zar(due - 4999), "reason": "More"}
    assert code(await client.post(url, json=too_much, headers={**gm, **idem()})) == "AMOUNT_INVALID"
    decide = f"/online-payments/refunds/{refund['id']}/decision"
    r = await client.post(decide, json={"approve": True}, headers={**sure, **idem()})
    assert code(r) == "SELF_APPROVAL"
    r = await client.post(decide, json={"approve": True}, headers={**desk, **idem()})
    assert code(r) == "PERMISSION_DENIED"
    assert await balance(client, me, base) == 0 and not stitch.refunds
    fin = await factory.step_up(hotel, "finance_manager", await factory.auth(hotel, "finance_manager"))
    r = await client.post(decide, json={"approve": True}, headers={**fin, **idem()})
    assert r.status_code == 200, r.text
    assert await balance(client, me, base) == 5000
    # The provider rejects it; someone sends it again, under a new key.
    await worker(app_state, worker_engine, owner_engine)
    stitch.refund_state = "RefundError"
    await worker(app_state, worker_engine, owner_engine)
    row = (await client.get("/online-payments/refunds", headers=gm)).json()["data"][0]
    assert row["status"] == "failed" and row["problem"]
    r = await client.post(f"/online-payments/refunds/{refund['id']}/retry", headers={**fin, **idem()})
    assert r.status_code == 200, r.text
    stitch.refund_state = "RefundCompleted"
    await worker(app_state, worker_engine, owner_engine)
    await worker(app_state, worker_engine, owner_engine)
    row = (await client.get("/online-payments/refunds", headers=gm)).json()["data"][0]
    assert row["status"] == "succeeded" and len(stitch.refunds) == 2
    other = await factory.hotel()
    their = await factory.step_up(other, "general_manager", await factory.auth(other, "general_manager"))
    assert code(await client.post(url, json=ask, headers={**their, **idem()})) == "NOT_FOUND"
    r = await client.post(decide, json={"approve": True}, headers={**their, **idem()})
    assert code(r) == "NOT_FOUND"


async def test_a_refund_whose_answer_was_lost_is_repeated_under_the_same_key(
    client, factory, owner_engine, mailbox, stitch, app_state, worker_engine, monkeypatch
):
    hotel, gm, me, base, _due = await stay_with_bill(client, factory, owner_engine, mailbox)
    await connect(client, factory, hotel)
    p = (await client.post(f"{base}/pay", json={}, headers={**me, **idem()})).json()
    stitch.paid()
    await client.get(f"/customer/payments/{p['id']}", headers=me)
    r = await client.post(
        f"/online-payments/{p['id']}/refunds", json={"reason": "Wrong bill"}, headers={**gm, **idem()}
    )
    fin = await factory.step_up(hotel, "finance_manager", await factory.auth(hotel, "finance_manager"))
    r = await client.post(
        f"/online-payments/refunds/{r.json()['id']}/decision",
        json={"approve": True},
        headers={**fin, **idem()},
    )
    assert r.status_code == 200, r.text
    real = stitch.answer

    def lost(url, kw):
        answer = real(url, kw)
        if "json" in kw and "clientRefundInitiate" in kw["json"]["query"]:
            raise httpx.ReadTimeout("no answer")  # Stitch did it; we never heard
        return answer

    monkeypatch.setattr(stitch, "answer", lost)
    await worker(app_state, worker_engine, owner_engine)
    monkeypatch.setattr(stitch, "answer", real)
    await worker(app_state, worker_engine, owner_engine)
    assert len(stitch.refunds) == 1


# --- A restaurant bill ----------------------------------------------------------------------


async def test_friends_split_a_restaurant_bill_and_the_waiter_gets_the_tips(
    client, factory, mailbox, stitch, owner_engine, app_state, worker_engine
):
    p = await place(client, factory)
    await include(client, p.gm)
    await connect(client, factory, p.hotel)
    waiter = await factory.auth(p.hotel, "waiter")
    me = await someone(client, mailbox)
    base = f"/customer/tables/{await token(p)}"
    c = await p.check(waiter)
    assert code(await client.get(f"{base}/pay", headers=me)) == "NOT_FOUND"  # not my bill yet
    lines = [{"menu_item_id": p.items["Burger"], "quantity": 2}]
    r = await client.post(
        f"{base}/orders", json={"lines": lines, "quoted_total": zar(31900)}, headers={**me, **idem()}
    )
    assert r.status_code == 201, r.text
    # The waiter still has to confirm the order, so the total is not final.
    assert (await client.get(f"{base}/pay", headers=me)).json()["wait"]
    assert code(await client.post(f"{base}/pay", json={}, headers={**me, **idem()})) == "OPEN_ORDERS"
    await p.post(waiter, f"/checks/{c['id']}/send")
    first = await client.post(f"{base}/pay", json={"amount": zar(15950)}, headers={**me, **idem()})
    assert first.status_code == 201, first.text
    stitch.paid()
    await client.get(f"/customer/payments/{first.json()['id']}", headers=me)
    seen = await p.get(waiter, f"/checks/{c['id']}")
    assert seen["status"] == "open" and seen["due"] == zar(15950)
    rest = (await client.post(f"{base}/pay", json={"tip": zar(3000)}, headers={**me, **idem()})).json()
    stitch.paid()
    assert (await client.get(f"/customer/payments/{rest['id']}", headers=me)).json()["applied"] == zar(18950)
    seen = await p.get(waiter, f"/checks/{c['id']}")
    assert seen["status"] == "paid" and {x["method"] for x in seen["payments"]} == {"online"}
    tips = await p.get(p.gm, f"/outlets/{p.o['id']}/tips")
    assert tips["people"][0]["owed"] == zar(2900 + 3000)  # the included service and the tip
    # Only a refund undoes an online payment, whole, and then the bill is open again.
    pid = seen["payments"][0]["id"]
    r = await p.post(p.gm, f"/checks/{c['id']}/payments/{pid}/reverse", {"reason": "Mistake"})
    assert code(r) == "INVALID_TRANSITION"
    ask = f"/online-payments/{rest['id']}/refunds"
    r = await client.post(ask, json={"amount": zar(1), "reason": "Part"}, headers={**p.gm, **idem()})
    assert code(r) == "AMOUNT_INVALID"
    r = await client.post(ask, json={"reason": "Wrong table"}, headers={**p.gm, **idem()})
    assert r.json()["amount"] == zar(18950)
    fin = await factory.step_up(p.hotel, "finance_manager", await factory.auth(p.hotel, "finance_manager"))
    r = await client.post(
        f"/online-payments/refunds/{r.json()['id']}/decision",
        json={"approve": True},
        headers={**fin, **idem()},
    )
    assert r.status_code == 200, r.text
    seen = await p.get(waiter, f"/checks/{c['id']}")
    assert seen["status"] == "open" and seen["due"] == zar(15950)
    tips = await p.get(p.gm, f"/outlets/{p.o['id']}/tips")
    assert tips["people"][0]["owed"] == zar(0)


# --- Bookings, notices, the admin panel -----------------------------------------------------


async def test_a_booking_is_paid_to_the_property_and_refunded_when_cancelled(
    client, factory, owner_engine, worker_engine, app_state, mailbox, stitch
):
    hotel, gm, slug = await live_property(client, factory, owner_engine, worker_engine, app_state)
    async with owner_engine.begin() as conn:  # the listed test property is in Ghana
        await conn.execute(text("UPDATE app.hotels SET country = 'ZA' WHERE id = :h"), {"h": hotel.id})
    await connect(client, factory, hotel)
    can = (await client.get(f"/marketplace/properties/{slug}/payment-options")).json()
    assert can["available"] and can["provider"] == "Stitch"
    me = await traveller(client, mailbox, f"own.{slug[-6:]}@example.com")
    b = (await _online(client, me, slug, 20, 22)).json()
    assert b["status"] == "held" and b["checkout_url"].startswith("https://secure.stitch.money/")
    check = f"/customer/bookings/{b['reference']}/payment-check"
    assert (await client.post(check, headers=me)).json()["status"] == "held"
    # The test page's button does nothing to a real provider's payment.
    r = await client.post(
        f"/customer/bookings/{b['reference']}/sandbox", json={"outcome": "succeeded"}, headers=me
    )
    assert code(r) == "INVALID_TRANSITION"
    stitch.paid()
    r = await client.post(check, headers=me)
    assert r.json()["status"] == "confirmed" and r.json()["payment_result"] == "confirmed", r.text
    r = await client.post(f"/customer/bookings/{b['reference']}/cancel", headers=me)
    assert r.json()["refunded"] == zar(300000)
    await worker(app_state, worker_engine, owner_engine)
    sent = [x for x in stitch.refunds.values() if x["paymentRequestId"] in stitch.asked]
    assert [x["amount"]["quantity"] for x in sent] == ["3000.00"]
    row = (await client.get("/online-payments/refunds", headers=gm)).json()["data"][0]
    assert row["purpose"] == "booking" and row["reference"] == b["reference"]


async def test_a_signed_notice_only_makes_us_ask_again(client, factory, owner_engine, mailbox, stitch):
    hotel, _gm, me, base, due = await stay_with_bill(client, factory, owner_engine, mailbox)
    _, c = await connect(client, factory, hotel)
    await client.post(f"{base}/pay", json={}, headers={**me, **idem()})
    ref = next(iter(stitch.asked))
    url = f"/online-payments/webhooks/{c['id']}"
    body = json.dumps({"type": "payment", "data": {"id": ref, "status": "complete"}}).encode()

    def signed(secret):
        now = int(time.time())
        return {
            "svix-id": "m1",
            "svix-timestamp": str(now),
            "svix-signature": sign_svix(secret, "m1", now, body),
            "content-type": "application/json",
        }

    r = await client.post(url, content=body, headers=signed("whsec_d3Jvbmc="))
    assert code(r) == "UNAUTHENTICATED"
    # The notice says "complete", but Stitch itself says pending: nothing is settled.
    assert (await client.post(url, content=body, headers=signed(HOOK))).json() == {"status": "checked"}
    assert await balance(client, me, base) == due
    stitch.paid()
    await client.post(url, content=body, headers=signed(HOOK))
    assert await balance(client, me, base) == 0
    gone = f"/online-payments/webhooks/{uuid.uuid4()}"
    assert code(await client.post(gone, content=body, headers=signed(HOOK))) == "NOT_FOUND"


async def test_the_test_provider_pays_and_never_works_in_production(
    client, factory, owner_engine, mailbox, app_state, monkeypatch
):
    hotel, _gm, me, base, _due = await stay_with_bill(client, factory, owner_engine, mailbox)
    await connect(client, factory, hotel, "sandbox")
    p = (await client.post(f"{base}/pay", json={}, headers={**me, **idem()})).json()
    assert p["sandbox"] and p["test_mode"] and "/pay/test?payment=" in p["checkout_url"]
    monkeypatch.setattr(app_state.settings, "app_env", "production")
    url = f"/customer/payments/{p['id']}/test-outcome"
    assert code(await client.post(url, json={"outcome": "succeeded"}, headers=me)) == "NOT_FOUND"
    assert (await client.get(f"{base}/pay", headers=me)).json()["available"] is False
    monkeypatch.undo()
    r = await client.post(url, json={"outcome": "succeeded"}, headers=me)
    assert r.json()["status"] == "succeeded", r.text
    assert await balance(client, me, base) == 0


async def test_admin_sees_connections_and_can_pause_a_provider(
    client, factory, owner_engine, mailbox, stitch
):
    hotel, gm, me, base, _due = await stay_with_bill(client, factory, owner_engine, mailbox)
    owner, _ = await connect(client, factory, hotel)
    admin = await platform(factory)
    assert code(await client.get("/admin/online-payments", headers=gm)) == "PERMISSION_DENIED"
    seen = (await client.get("/admin/online-payments", headers=admin)).json()
    assert str(hotel.id) in {c["property_id"] for c in seen["connections"]}
    url = "/admin/online-payments/providers/stitch"
    off = {"enabled": False, "note": "Stitch has an outage."}
    assert code(await client.put(url, json=off, headers=gm)) == "PERMISSION_DENIED"
    assert code(await client.put(url, json=off, headers=admin)) == "STEP_UP_REQUIRED"
    sure = step_up(factory, admin)
    try:
        r = await client.put(url, json=off, headers=sure)
        assert r.status_code == 200, r.text
        assert (await client.get(f"{base}/pay", headers=me)).json()["available"] is False
        shown = (await client.get("/online-payments/setup", headers=owner)).json()["providers"]
        assert next(p for p in shown if p["name"] == "stitch")["note"] == "Stitch has an outage."
    finally:
        await client.put(url, json={"enabled": True}, headers=sure)
    assert (await client.get(f"{base}/pay", headers=me)).json()["available"] is True
