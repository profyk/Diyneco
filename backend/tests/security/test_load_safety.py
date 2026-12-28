"""The API stays quick and up under load: sign-in off the event loop, body limit, compression,
and rate limits that survive a Redis outage."""

from __future__ import annotations

import asyncio
import gzip
import time

import pytest
from sqlalchemy.exc import TimeoutError as PoolTimeoutError
from starlette.responses import PlainTextResponse
from starlette.websockets import WebSocketDisconnect, WebSocketState

from app.core import crypto
from app.core.middleware import MAX_BODY_BYTES, BodyLimitMiddleware
from app.core.ratelimit import LIMITS, RedisRateLimiter
from app.realtime import gateway


async def test_a_password_check_does_not_hold_up_other_requests(monkeypatch):
    def slow(stored: str | None, secret: str) -> bool:
        time.sleep(0.5)
        return True

    monkeypatch.setattr(crypto, "verify_secret", slow)
    check = asyncio.create_task(crypto.verify_secret_async("x", "y"))
    ticks = 0
    while not check.done():
        await asyncio.sleep(0.01)
        ticks += 1
    assert await check is True
    assert ticks > 5  # the loop kept running meanwhile


async def test_the_threaded_hash_is_the_same_hash():
    stored = await crypto.hash_secret_async("correct horse")
    assert await crypto.verify_secret_async(stored, "correct horse")
    assert not await crypto.verify_secret_async(stored, "wrong")
    assert not await crypto.verify_secret_async(None, "anything")


async def test_a_body_over_the_limit_is_refused(client):
    r = await client.post(
        "/auth/login",
        content=b" " * (MAX_BODY_BYTES + 1),
        headers={"Content-Type": "application/json", "Origin": "http://localhost:3001"},
    )
    assert r.status_code == 413
    assert r.json()["error"]["message"] == "The request is too large."
    assert r.json()["error"]["request_id"] == r.headers["x-request-id"]
    assert r.headers["access-control-allow-origin"] == "http://localhost:3001"  # the app can read it


async def test_a_body_without_a_length_is_stopped_while_it_arrives(client):
    async def chunks():
        for _ in range(200):
            yield b" " * 100_000

    r = await client.post("/auth/login", content=chunks(), headers={"Content-Type": "application/json"})
    assert r.status_code == 413
    assert r.json()["error"]["message"] == "The request is too large."


async def test_the_limit_counts_bytes_not_the_claimed_length():
    async def app(scope, receive, send):
        while (await receive()).get("more_body"):
            pass
        await PlainTextResponse("ok")(scope, receive, send)

    parts = [{"type": "http.request", "body": b"x" * 6, "more_body": True}] * 3
    stream = iter(parts)

    async def receive():
        return next(stream)

    scope = {"type": "http", "path": "/", "headers": [(b"content-length", b"1")]}
    raised = None
    try:
        await BodyLimitMiddleware(app, max_bytes=10)(scope, receive, None)
    except Exception as exc:
        raised = exc
    assert getattr(raised, "status_code", None) == 413
    assert len(list(stream)) == 1  # stopped at the second part


async def test_large_answers_are_compressed_and_sign_in_is_not(client):
    async with client.stream("GET", "/openapi.json", headers={"Accept-Encoding": "gzip"}) as r:
        raw = b"".join([part async for part in r.aiter_raw()])
        assert r.headers["content-encoding"] == "gzip"
        assert "accept-encoding" in r.headers["vary"].lower()
    assert len(raw) < len(gzip.decompress(raw)) / 4
    body = {"email": "nobody@example.com", "password": "x" * 12}
    r = await client.post("/auth/login", json=body, headers={"Accept-Encoding": "gzip"})
    assert "content-encoding" not in r.headers


async def test_rate_limits_hold_without_redis():
    limiter = RedisRateLimiter("redis://127.0.0.1:1/0")  # nothing listens there
    limit, _ = LIMITS["site_lead"]
    started = time.monotonic()
    decisions = [await limiter.hit("site_lead", "1.2.3.4") for _ in range(limit + 1)]
    assert [d.allowed for d in decisions] == [True] * limit + [False]
    assert await limiter.peek("site_lead", "1.2.3.4") == limit + 1
    assert time.monotonic() - started < 5  # Redis is left alone after the first failure


async def test_a_page_that_left_before_the_answer_is_no_error():
    class Gone:
        application_state = WebSocketState.CONNECTED

        async def accept(self):
            return None

        async def receive_json(self):
            return {"op": "not-auth"}

        async def close(self, code, reason):
            raise WebSocketDisconnect(1006)

    await gateway.serve(Gone(), None, None)


@pytest.mark.parametrize(
    ("problem", "status", "code"),
    [
        (RuntimeError("secret detail"), 500, "INTERNAL_ERROR"),
        (TimeoutError(), 503, "SERVICE_UNAVAILABLE"),  # opening a database connection took too long
        (ConnectionRefusedError(), 503, "SERVICE_UNAVAILABLE"),
        (PoolTimeoutError(), 503, "SERVICE_UNAVAILABLE"),  # every connection is in use
    ],
)
async def test_the_app_can_read_an_unexpected_error(client, app_state, monkeypatch, problem, status, code):
    async def broken(*_args: object, **_kwargs: object) -> None:
        raise problem

    monkeypatch.setattr(app_state.limiter, "hit", broken)
    r = await client.post(
        "/auth/login",
        json={"email": "someone@example.com", "password": "a long password"},
        headers={"Origin": "http://localhost:3001"},
    )
    assert r.status_code == status
    assert r.headers["access-control-allow-origin"] == "http://localhost:3001"
    assert r.json()["error"]["code"] == code
    assert r.json()["error"]["request_id"] == r.headers["x-request-id"]
    assert "secret detail" not in r.text
