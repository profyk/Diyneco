"""ASGI middleware: request id, security headers, rate-limit headers, body size, compression.

Pure ASGI (not BaseHTTPMiddleware) so context variables set here are visible to handlers.
"""

from __future__ import annotations

import re
import uuid

from starlette.datastructures import MutableHeaders
from starlette.exceptions import HTTPException
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.errors import too_large_response, unexpected_response
from app.core.logging import request_id_var, security_event

_VALID_REQUEST_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")

SECURITY_HEADERS = {
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "strict-origin-when-cross-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cache-Control": "no-store",
    "Cross-Origin-Resource-Policy": "same-site",
}
HSTS = "max-age=63072000; includeSubDomains; preload"


class RequestContextMiddleware:
    def __init__(self, app: ASGIApp, *, hsts: bool) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        incoming = dict(scope.get("headers") or []).get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _VALID_REQUEST_ID.match(incoming) else str(uuid.uuid4())
        token = request_id_var.set(request_id)
        state = scope.setdefault("state", {})

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers["X-Request-Id"] = request_id
                for k, v in SECURITY_HEADERS.items():
                    headers.setdefault(k, v)
                if self.hsts:
                    headers["Strict-Transport-Security"] = HSTS
                for k, v in (state.get("rate_headers") or {}).items():
                    headers.setdefault(k, v)
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            request_id_var.reset(token)


MAX_BODY_BYTES = 5 * 1024 * 1024  # JSON and CSV imports; files go straight to storage


class BodyLimitMiddleware:
    """Refuses a body over the limit before it fills memory, whether or not its length is given."""

    def __init__(self, app: ASGIApp, *, max_bytes: int = MAX_BODY_BYTES, skip: tuple[str, ...] = ()) -> None:
        self.app = app
        self.max_bytes = max_bytes
        self.skip = skip

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http" or (self.skip and scope["path"].startswith(self.skip)):
            await self.app(scope, receive, send)
            return
        length = dict(scope.get("headers") or []).get(b"content-length", b"")
        if length.isdigit() and int(length) > self.max_bytes:
            security_event("request.too_large", path=scope["path"])
            await too_large_response()(scope, receive, send)
            return
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            seen += len(message.get("body") or b"")
            if seen > self.max_bytes:
                security_event("request.too_large", path=scope["path"])
                raise HTTPException(413)  # FastAPI passes this one through while reading a body
            return message

        await self.app(scope, limited, send)


class UnexpectedErrorMiddleware:
    """Answers an unhandled error inside CORS. Starlette's own handler sits outside it, so the
    browser hides that answer from the app, which can then only say "Failed to fetch"."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def watched(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, receive, watched)
        except Exception as exc:
            if started:
                raise
            await unexpected_response(exc)(scope, receive, send)


class CompressMiddleware:
    """Gzip for larger answers. Never for sign-in: secrets and typed input do not mix there."""

    def __init__(self, app: ASGIApp, *, skip: tuple[str, ...] = ()) -> None:
        self.app = app
        self.gzip = GZipMiddleware(app, minimum_size=1000, compresslevel=5)
        self.skip = skip

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        plain = scope["type"] != "http" or scope["path"].startswith(self.skip)
        await (self.app if plain else self.gzip)(scope, receive, send)
