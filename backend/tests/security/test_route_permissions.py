"""No route can be called by someone it was not assigned to, whatever the apps show (D127).

Two nets over every route the API serves:
- each route either names the permission it needs, or is on a short reviewed list saying who
  else may call it (the public, a paired device, a traveller, the signed-in account itself);
- each route that names a permission is really called, over HTTP, by accounts whose roles do
  not hold it, and must answer PERMISSION_DENIED."""

from __future__ import annotations

import importlib
import pkgutil
import re
import uuid

import pytest
from fastapi import APIRouter
from fastapi.routing import APIRoute
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.api import v1
from tests.api.test_admin import platform, step_up
from tests.api.test_room_service import idem

# Guards that identify the caller without a named permission; the handler works only on what
# belongs to that caller.
OWN_THINGS = {"get_traveller", "get_device_active", "get_device_any_state", "_board_viewer"}
# Everything else without a named permission. Adding a line here is a security decision.
REVIEWED = re.compile(
    r"^(POST /auth/(login|staff-code/login|platform/login|mfa/verify|mfa/enroll|refresh|logout|step-up"
    r"|password/(forgot|reset)|email/(verify|verify-code|resend)|invitations/\{token\}/accept"
    r"|platform-invitations/accept)"
    r"|GET /auth/(me|sessions)|DELETE /auth/sessions/\{session_id\}|PUT /auth/pin"
    r"|(PUT|GET) /dev-storage/\{token\}|POST /devices/(pair|token)"
    r"|GET /health|POST /signup|GET /currencies|GET /countries(/\{code\}/regions)?|GET /plans"
    r"|GET /legal/(documents(/\{document_id\})?|pending)|POST /legal/accept"
    r"|GET /marketplace/.+|POST /marketplace/(feedback|properties/\{slug\}/reviews/\{review_id\}/report)"
    r"|POST /customer/auth/(register|resend|verify|login|refresh|forgot|reset)"
    # What the sign-in screens offer (public by design), and trading a Supabase token, which the
    # service checks with Supabase, for a traveller session (D122).
    r"|GET /customer/auth/options|POST /customer/auth/supabase"
    r"|POST /online-payments/webhooks/\{connection_id\}|POST /billing/webhooks/stitch"
    r"|GET /site/(settings|entry|preview|posts|sitemap|redirects|media/\{media_id\}/\{width\}\.webp)"
    r"|POST /site/(leads|views)"
    # Owners only: the service lists the caller's own hotels and refuses everyone else.
    r"|POST /hotels|GET /portfolio(/billing|/payments/\{group_id\})?"
    r"|POST /portfolio/(payments|payments/\{group_id\}/sandbox|invitations))$"
)


def _guards(dependant) -> tuple[set[str], set[str]]:  # type: ignore[no-untyped-def]
    names: set[str] = set()
    permissions: set[str] = set()
    call = dependant.call
    if call is not None:
        names.add(getattr(call, "__name__", ""))
        if getattr(call, "__qualname__", "").startswith("require_permission."):
            permissions |= {
                c.cell_contents
                for c in call.__closure__ or ()
                if isinstance(c.cell_contents, str) and "." in c.cell_contents
            }
    for sub in dependant.dependencies:
        n, p = _guards(sub)
        names |= n
        permissions |= p
    return names, permissions


def _routes() -> list[tuple[str, str, set[str], set[str]]]:
    routers = {
        id(v): v
        for m in pkgutil.iter_modules(v1.__path__)
        for v in vars(importlib.import_module(f"app.api.v1.{m.name}")).values()
        if isinstance(v, APIRouter)
    }
    out = []
    for router in routers.values():
        for r in router.routes:
            if isinstance(r, APIRoute):
                names, permissions = _guards(r.dependant)
                out.extend((method, r.path, names, permissions) for method in sorted(r.methods))
    return out


ROUTES = _routes()


def test_the_walk_sees_every_route_the_api_serves(app):
    served = {
        (m.upper(), path.removeprefix("/api/v1"))
        for path, ops in app.openapi()["paths"].items()
        for m in ops
        if m in ("get", "post", "put", "patch", "delete")
    }
    assert len(served) > 450
    assert served - {(m, p) for m, p, _, _ in ROUTES} == set()


def test_every_route_says_who_may_call_it():
    unguarded = [
        f"{method} {path}"
        for method, path, names, permissions in ROUTES
        if not permissions and not names & OWN_THINGS and not REVIEWED.match(f"{method} {path}")
    ]
    assert unguarded == []


async def _grants(owner_engine) -> dict[str, set[str]]:  # type: ignore[no-untyped-def]
    async with owner_engine.connect() as conn:
        rows = await conn.execute(
            text(
                "SELECT r.code, rp.permission_code FROM app.roles r "
                "JOIN app.role_permissions rp ON rp.role_id = r.id WHERE r.hotel_id IS NULL"
            )
        )
        grants: dict[str, set[str]] = {}
        for role, permission in rows:
            grants.setdefault(role, set()).add(permission)
    return grants


async def _refused(client, method: str, path: str, headers: dict[str, str]) -> str | None:
    """None when the API answers PERMISSION_DENIED, else what it did instead."""
    concrete = re.sub(r"\{[^}]+\}", str(uuid.uuid4()), path)
    kwargs = {"headers": {**headers, **idem()}}
    if method in ("POST", "PUT", "PATCH"):
        kwargs["json"] = {}
    out = await client.request(method, concrete, **kwargs)
    code = out.json().get("error", {}).get("code") if out.status_code >= 400 else None
    return None if (out.status_code, code) == (403, "PERMISSION_DENIED") else f"{out.status_code} {code}"


async def test_platform_routes_refuse_every_role_without_the_permission(client, factory, owner_engine):
    grants = {r: p for r, p in (await _grants(owner_engine)).items() if r.startswith("platform_")}
    assert len(grants) == 15
    wrong = []
    for role, held in grants.items():
        # A step-up token too, so nothing but the missing permission can be the reason.
        headers = step_up(factory, await platform(factory, role))
        for method, path, _, needs in ROUTES:
            if needs and all(p.startswith("platform.") for p in needs) and not needs <= held:
                answer = await _refused(client, method, path, headers)
                if answer:
                    wrong.append(f"{role}: {method} {path} answered {answer}")
    assert wrong == []


async def test_hotel_routes_refuse_the_strongest_and_weakest_role_without_the_permission(
    client, factory, owner_engine
):
    grants = {r: p for r, p in (await _grants(owner_engine)).items() if not r.startswith("platform_")}
    by_strength = sorted(grants, key=lambda r: (len(grants[r]), r))
    hotel = await factory.hotel(roles=tuple(by_strength))
    headers = {}
    for role in by_strength:
        auth = await factory.auth(hotel, role)
        headers[role] = await factory.step_up(hotel, role, auth)
    wrong = []
    checked = 0
    for method, path, _, needs in ROUTES:
        if not needs or any(p.startswith("platform.") for p in needs):
            continue
        without = [r for r in by_strength if not needs <= grants[r]]
        for role in {without[0], without[-1]} if without else ():
            answer = await _refused(client, method, path, headers[role])
            checked += 1
            if answer:
                wrong.append(f"{role}: {method} {path} answered {answer}")
    assert wrong == []
    assert checked > 300


async def test_owner_only_permissions_cannot_be_granted_to_another_role(owner_engine):
    for permission in ("platform.staff.manage", "platform.company.manage"):
        with pytest.raises(DBAPIError, match="only the owner holds"):
            async with owner_engine.begin() as conn:
                await conn.execute(
                    text(
                        "INSERT INTO app.role_permissions (role_id, permission_code) "
                        "SELECT id, :p FROM app.roles WHERE hotel_id IS NULL AND code = 'platform_support'"
                    ),
                    {"p": permission},
                )


async def test_the_audit_trail_shows_staff_actions_only(client, factory):
    owner = await platform(factory)
    hotel = await factory.hotel(roles=("hotel_owner",))
    suspended = await client.post(
        f"/admin/hotels/{hotel.id}/suspend",
        json={"reason": "Audit trail test"},
        headers={**step_up(factory, owner), **idem()},
    )
    assert suspended.status_code == 200, suspended.text
    auditor = await platform(factory, "platform_auditor")
    page = await client.get("/admin/audit", params={"limit": 1}, headers=auditor)
    assert page.status_code == 200, page.text
    newest = page.json()["data"][0]
    assert newest["hotel_id"] == str(hotel.id) and newest["reason"] == "Audit trail test"
    assert "ip" not in newest and page.json()["next_cursor"] == str(newest["id"])
    older = await client.get("/admin/audit", params={"before": newest["id"]}, headers=auditor)
    assert all(e["id"] < newest["id"] for e in older.json()["data"])
    support = await platform(factory, "platform_support")
    assert (await client.get("/admin/audit", headers=support)).json()["error"]["code"] == "PERMISSION_DENIED"
