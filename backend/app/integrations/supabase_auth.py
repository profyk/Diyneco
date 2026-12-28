"""Supabase Auth, for travellers only (D122). It proves who someone is (Google, Apple, or an
emailed code and a password); Diyneco then opens its own traveller session.

The token is checked by asking Supabase who it belongs to, so a token that was revoked, or whose
user was deleted or banned, is refused at once. The user's own metadata is never trusted: only
fields Supabase itself sets (id, email, email_confirmed_at) decide anything.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from app.core.config import Settings
from app.core.errors import AppError

TIMEOUT_S = 10.0


@dataclass(frozen=True)
class AuthUser:
    id: uuid.UUID
    email: str
    suggested_name: str | None  # what the person or their provider typed; only ever a suggestion


async def _call(settings: Settings, method: str, path: str, key: str, bearer: str) -> httpx.Response:
    base = (settings.supabase_url or "").rstrip("/")
    try:
        async with httpx.AsyncClient(timeout=TIMEOUT_S) as client:
            res = await client.request(
                method, f"{base}/auth/v1{path}", headers={"apikey": key, "Authorization": f"Bearer {bearer}"}
            )
    except httpx.HTTPError as exc:
        raise AppError("SERVICE_UNAVAILABLE", "Sign-in is not answering. Try again in a moment.") from exc
    if res.status_code >= 500 or res.status_code == 429:
        raise AppError("SERVICE_UNAVAILABLE", "Sign-in is not answering. Try again in a moment.")
    return res


async def user_of(settings: Settings, access_token: str) -> AuthUser:
    res = await _call(settings, "GET", "/user", settings.supabase_publishable_key or "", access_token)
    if res.status_code != 200:
        raise AppError("UNAUTHENTICATED", "Sign in again.")
    data: dict[str, Any] = res.json()
    email = str(data.get("email") or "").strip().lower()
    if data.get("is_anonymous") or not email or not data.get("email_confirmed_at"):
        raise AppError("UNAUTHENTICATED", "Confirm your email first.", details={"reason": "email_unverified"})
    meta = data.get("user_metadata") or {}
    name = str(meta.get("full_name") or meta.get("name") or "").strip()[:120]
    return AuthUser(id=uuid.UUID(str(data["id"])), email=email, suggested_name=name or None)


async def delete_user(settings: Settings, user_id: uuid.UUID) -> None:
    """Removes the sign-in itself when a traveller deletes their account."""
    key = settings.supabase_service_role_key or ""
    res = await _call(settings, "DELETE", f"/admin/users/{user_id}", key, key)
    if res.status_code not in (200, 204, 404):
        raise AppError("SERVICE_UNAVAILABLE", "Your account could not be deleted just now. Try again.")
