"""Request dependencies: transaction, principal, tenancy, permissions, step-up, rate limits.

Authorisation always checks a permission code, never a role name. The hotel always comes
from the token, never from the request; X-Hotel-Id, if sent, must equal the token's hotel.
"""

from __future__ import annotations

import ipaddress
import re
import uuid
from collections.abc import AsyncIterator, Callable, Coroutine
from dataclasses import dataclass
from typing import Annotated, Any, Literal

from fastapi import Depends, Request
from fastapi.dependencies.models import Dependant
from sqlalchemy import select, text, update

from app.core import crypto
from app.core.crypto import CARD_FIELD_NAMES, ID_NUMBER_FIELDS, is_sa_id_number, looks_like_card_number
from app.core.errors import AppError
from app.core.logging import request_id_var, security_event
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.events import ApiKey
from app.models.tenancy import Hotel, HotelUser, Role, RolePermission, Session, SupportGrant, User, UserRole
from app.services.devices import check_device
from app.services.idempotency import IdempotencyClaim, claim, parse_key, request_fingerprint
from app.services.integrations import key_scopes

PrincipalKind = Literal["staff", "platform", "device", "kitchen_session", "api_key", "support"]

# What a platform support grant may read inside a hotel (DECISIONS D48): GET only, and only
# permissions whose endpoints never return guest personal data. Guests, stays, folios,
# invoices and audit logs are left out.
SUPPORT_PERMISSIONS = frozenset(
    {
        "hotel.read",
        "settings.read",
        "rooms.read",
        "devices.read",
        "staff.read",
        "menu.read",
        "kitchen.view",
        "orders.read",
        "deliveries.view",
        "payments.read",
        "reports.read",
        "subscription.read",
    }
)
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def state_of(request: Request) -> AppState:
    st: AppState = request.app.state.diyneco
    return st


def client_ip(request: Request) -> str | None:
    """The peer address, or None when it is not an IP (audit and session columns are inet)."""
    host = request.client.host if request.client else None
    try:
        return str(ipaddress.ip_address(host)) if host else None
    except ValueError:
        return None


# --- Transaction ---------------------------------------------------------------------------


async def _uow(request: Request) -> AsyncIterator[UnitOfWork]:
    db = state_of(request).db
    async with db.sessionmaker() as session:
        uow = UnitOfWork(session, db.sessionmaker)
        await session.begin()
        try:
            yield uow
        except BaseException:
            await session.rollback()
            raise
        await session.commit()
    await uow.run_after_commit()


# scope="function": commit happens after the endpoint returns but before the response is
# sent, so a client never sees success for a transaction that failed to commit.
Uow = Annotated[UnitOfWork, Depends(_uow, scope="function")]


# --- Request hygiene -----------------------------------------------------------------------


def _query_names(dep: Dependant) -> set[str]:
    names = {p.alias for p in dep.query_params}
    for sub in dep.dependencies:
        names |= _query_names(sub)
    return names


async def reject_unknown_query(request: Request) -> None:
    """Only documented filters are accepted (API spec, Conventions)."""
    route = request.scope.get("route")
    dependant = getattr(route, "dependant", None)
    if dependant is None or not request.query_params:
        return
    unknown = sorted(set(request.query_params.keys()) - _query_names(dependant))
    if unknown:
        raise AppError(
            "VALIDATION_FAILED",
            "Unknown query parameter.",
            details={
                "fields": [
                    {"field": n, "problem": "Unknown query parameter.", "type": "extra_forbidden"}
                    for n in unknown
                ]
            },
        )


def _scan_for_card_data(value: Any, path: str = "") -> str | None:
    if isinstance(value, dict):
        for k, v in value.items():
            p = f"{path}.{k}" if path else str(k)
            if str(k).lower() in CARD_FIELD_NAMES:
                return p
            if str(k).lower() in ID_NUMBER_FIELDS and isinstance(v, str) and is_sa_id_number(v):
                continue
            found = _scan_for_card_data(v, p)
            if found:
                return found
    elif isinstance(value, list):
        for i, v in enumerate(value):
            found = _scan_for_card_data(v, f"{path}[{i}]")
            if found:
                return found
    elif isinstance(value, str | int) and not isinstance(value, bool) and looks_like_card_number(str(value)):
        return path or "body"
    return None


async def reject_card_data(request: Request) -> None:
    """No card numbers, CVV, PIN-block or track data are accepted anywhere (PCI scope)."""
    if request.method in SAFE_METHODS:
        return
    if "application/json" not in request.headers.get("content-type", ""):
        return
    try:
        body = await request.json()
    except ValueError:
        return  # malformed JSON is reported by validation
    field = _scan_for_card_data(body)
    if field:
        security_event("payment.card_data_rejected", field=field, path=request.url.path)
        raise AppError("CARD_DATA_REJECTED", details={"field": field})


# --- Rate limits ---------------------------------------------------------------------------


async def _limit(request: Request, bucket: str, key: str) -> None:
    decision = await state_of(request).limiter.hit(bucket, key)
    request.state.rate_headers = {
        "RateLimit-Limit": str(decision.limit),
        "RateLimit-Remaining": str(decision.remaining),
        "RateLimit-Reset": str(decision.reset_s),
    }
    if not decision.allowed:
        raise AppError(
            "RATE_LIMITED", headers={**request.state.rate_headers, "Retry-After": str(decision.reset_s)}
        )


async def limit_auth_ip(request: Request) -> None:
    await _limit(request, "auth_ip", client_ip(request) or "unknown")


async def limit_auth_refresh_ip(request: Request) -> None:
    await _limit(request, "auth_refresh_ip", client_ip(request) or "unknown")


# --- Principals ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Principal:
    kind: PrincipalKind
    user_id: uuid.UUID | None
    session_id: uuid.UUID | None
    hotel_id: uuid.UUID | None
    hotel_user_id: uuid.UUID | None
    permissions: frozenset[str]
    amr: tuple[str, ...]
    name: str
    role_names: tuple[str, ...]
    device_id: uuid.UUID | None = None
    mfa_pending: bool = False
    api_key_id: uuid.UUID | None = None

    @property
    def uid(self) -> uuid.UUID:
        if self.user_id is None:
            raise AppError("UNAUTHENTICATED")
        return self.user_id

    @property
    def sid(self) -> uuid.UUID:
        if self.session_id is None:
            raise AppError("UNAUTHENTICATED")
        return self.session_id

    @property
    def label(self) -> str:
        roles = ", ".join(self.role_names)
        return f"{self.name} ({roles})" if roles else self.name

    @property
    def idempotency_key(self) -> str:
        if self.kind in ("device",):
            return f"device:{self.device_id}"
        if self.kind == "api_key":
            return f"api_key:{self.api_key_id}"
        return f"user:{self.user_id}"

    def platform_actor(self, request: Request) -> dict[str, Any]:
        """Actor fields for platform-level audit entries (hotel_id NULL)."""
        return {
            "actor_type": "platform",
            "actor_id": self.user_id,
            "actor_label": self.label,
            "ip": client_ip(request),
            "request_id": request_id_var.get(),
        }

    def for_hotel(self, request: Request, hotel_id: uuid.UUID) -> TenantContext:
        """A platform user acting on one hotel: the write runs and is audited in its context."""
        if self.kind != "platform":
            raise AppError("PERMISSION_DENIED")
        return TenantContext(
            hotel_id=hotel_id,
            actor_type="platform",
            actor_id=self.user_id,
            actor_label=self.label,
            device_id=None,
            ip=client_ip(request),
            request_id=request_id_var.get(),
        )

    def tenant(self, request: Request) -> TenantContext:
        if self.hotel_id is None:
            raise AppError("PERMISSION_DENIED")
        actor_types = {
            "platform": "platform",
            "support": "platform",
            "device": "device",
            "api_key": "api_key",
        }
        return TenantContext(
            hotel_id=self.hotel_id,
            actor_type=actor_types.get(self.kind, "user"),
            actor_id=self.api_key_id if self.kind == "api_key" else self.user_id,
            actor_label=self.label,
            device_id=self.device_id,
            ip=client_ip(request),
            request_id=request_id_var.get(),
        )


_BEARER = re.compile(r"^Bearer ([A-Za-z0-9_\-.]+)$")


def bearer_token(request: Request) -> str:
    match = _BEARER.match(request.headers.get("authorization", ""))
    if not match:
        raise AppError("UNAUTHENTICATED")
    return match.group(1)


_API_KEY = re.compile(r"^dyk_(live|test)_[0-9A-Za-z]{43}$")


# Reachable while a subscription is suspended: paying and managing billing, and the account itself.
_BILLING_OPEN = ("/subscription", "/auth/")
_GATE_SQL = text(
    "SELECT EXISTS (SELECT 1 FROM app.subscriptions WHERE hotel_id = :h AND status = 'suspended')"
    " AND (SELECT read_only_when_suspended FROM app.billing_settings)"
)


async def _write_gate(s: Any, request: Request, hotel_id: uuid.UUID, hotel_status: str) -> None:
    """Writes stop while Diyneco has suspended the hotel. A subscription suspended for
    non-payment makes the hotel's staff and API keys read-only the same way, except for
    billing, so the hotel can always pay and recover (DECISIONS D79). Nothing is deleted.
    The billing settings can turn this off."""
    if request.method in SAFE_METHODS:
        return
    if hotel_status in ("suspended", "closed"):
        raise AppError("HOTEL_SUSPENDED", "This hotel's account is suspended. Data can still be viewed.")
    path = request.url.path
    rel = path.split("/api/v1", 1)[1] if "/api/v1" in path else path
    if rel.startswith(_BILLING_OPEN):
        return
    if (await s.execute(_GATE_SQL, {"h": hotel_id})).scalar_one():
        raise AppError(
            "SUBSCRIPTION_SUSPENDED",
            "Your subscription is suspended for an unpaid invoice. Data can still be viewed; "
            "pay in Settings > Plan to carry on.",
        )


async def _api_key_principal(request: Request, uow: UnitOfWork) -> Principal:
    """A hotel integration (X-Api-Key): the key's scopes only, read-only for sandbox keys,
    under its hotel's context (DECISIONS D50)."""
    secret = request.headers.get("x-api-key", "")
    s = uow.session
    found = None
    if _API_KEY.match(secret):
        found = (
            await s.execute(text("SELECT * FROM app.api_key_lookup(:h)"), {"h": crypto.sha256(secret)})
        ).first()
    if found is None:
        await _limit(request, "auth_ip", f"ip:{client_ip(request)}")
        raise AppError("UNAUTHENTICATED", "That API key is not valid.")
    key_id, hotel_id = found
    await set_tenant(s, hotel_id)
    key = (await s.execute(select(ApiKey).where(ApiKey.id == key_id))).scalar_one()
    hotel_status = (await s.execute(select(Hotel.status).where(Hotel.id == hotel_id))).scalar_one()
    await _write_gate(s, request, hotel_id, hotel_status)
    if hotel_status == "pending_approval":
        raise AppError("PERMISSION_DENIED", "This hotel is not approved yet.")
    await _limit(request, "staff", f"api_key:{key_id}")
    await s.execute(
        update(ApiKey)
        .where(ApiKey.id == key_id)
        .values(last_used_at=text("now()"), usage_count=ApiKey.usage_count + 1)
    )
    principal = Principal(
        kind="api_key",
        user_id=None,
        session_id=None,
        hotel_id=hotel_id,
        hotel_user_id=None,
        permissions=key_scopes(key.environment, key.scopes),
        amr=(),
        name=f"API key {key.name}",
        role_names=(),
        api_key_id=key_id,
    )
    request.state.principal = principal
    return principal


async def _resolve_principal(request: Request, uow: UnitOfWork, *, allow_mfa_pending: bool) -> Principal:
    if "x-api-key" in request.headers and "authorization" not in request.headers:
        return await _api_key_principal(request, uow)
    return await _token_principal(request, uow, allow_mfa_pending=allow_mfa_pending)


async def _token_principal(request: Request, uow: UnitOfWork, *, allow_mfa_pending: bool) -> Principal:
    st = state_of(request)
    claims = st.jwt.verify(bearer_token(request), "access")
    kind = claims.get("kind")
    if kind not in ("staff", "platform", "kitchen_session", "support"):
        raise AppError("UNAUTHENTICATED")  # device tokens use the device dependencies
    try:
        user_id = uuid.UUID(str(claims["sub"]))
        session_id = uuid.UUID(str(claims["sid"]))
        hotel_id = uuid.UUID(str(claims["hid"])) if claims.get("hid") else None
    except (KeyError, ValueError) as exc:
        raise AppError("UNAUTHENTICATED") from exc
    amr = tuple(claims.get("amr") or ())
    mfa_pending = bool(claims.get("mfa_pending"))
    if mfa_pending and not allow_mfa_pending:
        raise AppError("MFA_REQUIRED", "Set up two-step sign-in to continue.", details={"next": "mfa_enroll"})

    if kind in ("staff", "kitchen_session", "support") and hotel_id is None:
        raise AppError("UNAUTHENTICATED")
    header_hotel = request.headers.get("x-hotel-id")
    if header_hotel and (hotel_id is None or header_hotel.lower() != str(hotel_id)):
        # The token is bound to one hotel; switching goes through /auth/refresh (G11).
        raise AppError("NOT_FOUND")

    s = uow.session
    await set_tenant(s, hotel_id, user_id)

    session_row = (
        await s.execute(
            select(Session.id).where(
                Session.id == session_id,
                Session.user_id == user_id,
                Session.revoked_at.is_(None),
                Session.expires_at > text("now()"),
            )
        )
    ).first()
    user = (await s.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if session_row is None or user is None or user.status not in ("active",):
        raise AppError("UNAUTHENTICATED")

    if kind == "platform":
        principal = await _platform_principal(s, user, session_id, amr, mfa_pending)
    elif kind == "support":
        assert hotel_id is not None  # noqa: S101 - checked above
        principal = await _support_principal(request, s, user, claims, hotel_id, session_id, amr)
    else:
        membership = (
            await s.execute(
                select(HotelUser).where(HotelUser.user_id == user_id, HotelUser.status == "active")
            )
        ).scalar_one_or_none()  # RLS: only rows of the token's hotel are visible
        if membership is None or membership.hotel_id != hotel_id:
            raise AppError("UNAUTHENTICATED")
        if claims.get("perms_v") != membership.perms_version:
            raise AppError(
                "UNAUTHENTICATED",
                "Your access changed. Please refresh your session.",
                details={"reason": "perms_changed"},
            )
        hotel_status = (
            await s.execute(select(Hotel.status).where(Hotel.id == hotel_id))
        ).scalar_one_or_none()
        if hotel_status is None:
            raise AppError("UNAUTHENTICATED")
        await _write_gate(s, request, hotel_id, hotel_status)
        rows = (
            await s.execute(
                select(Role.name, RolePermission.permission_code)
                .select_from(UserRole)
                .join(Role, Role.id == UserRole.role_id)
                .outerjoin(RolePermission, RolePermission.role_id == Role.id)
                .where(UserRole.hotel_user_id == membership.id)
            )
        ).all()
        permissions = frozenset(r[1] for r in rows if r[1] is not None)
        device_id = None
        if kind == "kitchen_session":
            device_id, permissions = await _kitchen_scope(s, claims, hotel_id, session_id, permissions)
        principal = Principal(
            kind="kitchen_session" if kind == "kitchen_session" else "staff",
            user_id=user_id,
            session_id=session_id,
            hotel_id=hotel_id,
            hotel_user_id=membership.id,
            permissions=permissions,
            amr=amr,
            name=user.name,
            role_names=tuple(sorted({r[0] for r in rows})),
            device_id=device_id,
            mfa_pending=mfa_pending,
        )

    await _limit(request, "staff", f"user:{user_id}")
    request.state.principal = principal
    return principal


async def _platform_principal(
    s: Any, user: User, session_id: uuid.UUID, amr: tuple[str, ...], mfa_pending: bool
) -> Principal:
    if not user.is_platform:
        raise AppError("UNAUTHENTICATED")
    if "mfa" not in amr and not mfa_pending:
        raise AppError("MFA_REQUIRED")
    rows = (
        await s.execute(
            text(
                "SELECT r.name, rp.permission_code FROM app.platform_user_roles pur "
                "JOIN app.roles r ON r.id = pur.role_id "
                "JOIN app.role_permissions rp ON rp.role_id = r.id WHERE pur.user_id = :u"
            ),
            {"u": user.id},
        )
    ).all()
    return Principal(
        kind="platform",
        user_id=user.id,
        session_id=session_id,
        hotel_id=None,
        hotel_user_id=None,
        permissions=frozenset(r[1] for r in rows),
        amr=amr,
        name=user.name,
        role_names=tuple(sorted({r[0] for r in rows})),
        mfa_pending=mfa_pending,
    )


async def _support_principal(
    request: Request,
    s: Any,
    user: User,
    claims: dict[str, Any],
    hotel_id: uuid.UUID,
    session_id: uuid.UUID,
    amr: tuple[str, ...],
) -> Principal:
    """A platform user inside one hotel through an active support grant: read-only, limited
    to SUPPORT_PERMISSIONS, and only until the grant expires or the hotel revokes it."""
    if not user.is_platform or "mfa" not in amr:
        raise AppError("UNAUTHENTICATED")
    try:
        grant_id = uuid.UUID(str(claims["gid"]))
    except (KeyError, ValueError) as exc:
        raise AppError("UNAUTHENTICATED") from exc
    active = (
        await s.execute(
            select(SupportGrant.id).where(
                SupportGrant.id == grant_id,
                SupportGrant.hotel_id == hotel_id,
                SupportGrant.platform_user_id == user.id,
                SupportGrant.revoked_at.is_(None),
                SupportGrant.expires_at > text("now()"),
            )
        )
    ).first()
    if active is None:
        raise AppError("UNAUTHENTICATED", "Support access has ended.", details={"reason": "support_ended"})
    if request.method not in SAFE_METHODS:
        raise AppError("PERMISSION_DENIED", "Support access is read-only.")
    return Principal(
        kind="support",
        user_id=user.id,
        session_id=session_id,
        hotel_id=hotel_id,
        hotel_user_id=None,
        permissions=SUPPORT_PERMISSIONS,
        amr=amr,
        name=user.name,
        role_names=("Diyneco Support",),
    )


async def _kitchen_scope(
    s: Any, claims: dict[str, Any], hotel_id: uuid.UUID, session_id: uuid.UUID, permissions: frozenset[str]
) -> tuple[uuid.UUID, frozenset[str]]:
    """A PIN sign-in on a kitchen display: kitchen permissions only, and only while that
    display stays paired and the session is bound to it (security spec, Kitchen display)."""
    try:
        device_id = uuid.UUID(str(claims["did"]))
    except (KeyError, ValueError) as exc:
        raise AppError("UNAUTHENTICATED") from exc
    bound = (await s.execute(select(Session.device_id).where(Session.id == session_id))).scalar_one()
    if bound != device_id:
        raise AppError("UNAUTHENTICATED")
    device = await check_device(s, hotel_id, device_id, room_claim=None, allow_locked=False)
    if device.kind != "kitchen":
        raise AppError("UNAUTHENTICATED")
    # Kitchen work plus marking dishes sold out (D67); never prices or anything else.
    kept = frozenset(p for p in permissions if p.startswith("kitchen.") or p == "menu.availability")
    return device_id, kept


async def get_principal(request: Request, uow: Uow) -> Principal:
    return await _resolve_principal(request, uow, allow_mfa_pending=False)


async def get_principal_allow_mfa_pending(request: Request, uow: Uow) -> Principal:
    """Only for the MFA enrolment endpoints and logout."""
    return await _resolve_principal(request, uow, allow_mfa_pending=True)


async def _resolve_device(request: Request, uow: UnitOfWork, *, allow_locked: bool) -> Principal:
    """Device token checks (API spec, Devices), in order: credential valid and not revoked,
    device enabled, hotel active, still bound to the token's room, room still exists."""
    claims = state_of(request).jwt.verify(bearer_token(request), "access", error_code="DEVICE_UNAUTHORISED")
    if claims.get("kind") != "device":
        raise AppError("DEVICE_UNAUTHORISED")
    try:
        device_id = uuid.UUID(str(claims["sub"]))
        hotel_id = uuid.UUID(str(claims["hid"]))
    except (KeyError, ValueError) as exc:
        raise AppError("DEVICE_UNAUTHORISED") from exc
    await set_tenant(uow.session, hotel_id, actor_device=device_id)
    device = await check_device(
        uow.session,
        hotel_id,
        device_id,
        room_claim=claims.get("rid") if claims.get("dk") == "guest" else None,
        allow_locked=allow_locked,
    )
    await _limit(request, "device", f"device:{device_id}")
    principal = Principal(
        kind="device",
        user_id=None,
        session_id=None,
        hotel_id=hotel_id,
        hotel_user_id=None,
        permissions=frozenset(),
        amr=(),
        name=device.label,
        role_names=(),
        device_id=device_id,
    )
    request.state.principal = principal
    request.state.device = device
    return principal


async def get_device_any_state(request: Request, uow: Uow) -> Principal:
    """Heartbeat: a locked device must still reach the server to learn it was unlocked."""
    return await _resolve_device(request, uow, allow_locked=True)


async def get_device_active(request: Request, uow: Uow) -> Principal:
    return await _resolve_device(request, uow, allow_locked=False)


CurrentPrincipal = Annotated[Principal, Depends(get_principal)]
DeviceAnyState = Annotated[Principal, Depends(get_device_any_state)]
DevicePrincipal = Annotated[Principal, Depends(get_device_active)]
PendingPrincipal = Annotated[Principal, Depends(get_principal_allow_mfa_pending)]


def require_permission(code: str) -> Callable[..., Coroutine[Any, Any, Principal]]:
    platform_permission = code.startswith("platform.")

    async def _check(request: Request, principal: CurrentPrincipal) -> Principal:
        # Platform permissions only ever for Diyneco staff, hotel permissions never for them
        # (D75), whatever a role might hold.
        wrong_kind = (principal.kind == "platform") != platform_permission
        if wrong_kind or code not in principal.permissions:
            security_event(
                "rbac.permission_denied",
                permission=code,
                user_id=str(principal.user_id),
                path=request.url.path,
            )
            raise AppError("PERMISSION_DENIED")
        return principal

    _check.__name__ = f"require_{code.replace('.', '_')}"
    return _check


async def require_step_up(request: Request, principal: CurrentPrincipal) -> Principal:
    """X-Step-Up token from POST /auth/step-up: 5 minutes, bound to this user and session."""
    if not has_step_up(request, principal):
        raise AppError("STEP_UP_REQUIRED")
    return principal


StepUp = Annotated[Principal, Depends(require_step_up)]


def has_step_up(request: Request, principal: Principal) -> bool:
    """For endpoints where only some changes need step-up (e.g. a rate change): False when
    no X-Step-Up header was sent, True when a valid one was, and STEP_UP_REQUIRED when the
    header is present but invalid or expired."""
    if not request.headers.get("x-step-up"):
        return False
    token = request.headers["x-step-up"]
    claims = state_of(request).jwt.verify(token, "step_up", error_code="STEP_UP_REQUIRED")
    if claims.get("sub") != str(principal.user_id) or claims.get("sid") != str(principal.session_id):
        raise AppError("STEP_UP_REQUIRED")
    if principal.hotel_id is not None and claims.get("hid") != str(principal.hotel_id):
        raise AppError("STEP_UP_REQUIRED")
    return True


# --- Idempotency ---------------------------------------------------------------------------
# Declare these FIRST in an endpoint's parameters. They do not touch the request's
# transaction, so they are set up before it and torn down after it: on failure, the
# request has already rolled back when the outcome is stored or the key released.


async def _claim(request: Request, principal_key: str) -> IdempotencyClaim:
    body = await request.body()
    return await claim(
        state_of(request).db.sessionmaker,
        principal_key,
        parse_key(request),
        request.method,
        request.url.path,
        request_fingerprint(request.method, request.url.path, body),
    )


# Each dependency yields directly (no nested generator), so an exception raised by the
# endpoint reaches the `except` below and the outcome is stored or the key released.


async def _idempotency_anon(request: Request) -> AsyncIterator[IdempotencyClaim]:
    claim_ = await _claim(request, "anon")
    try:
        yield claim_
    except BaseException as exc:
        await claim_.fail(exc)
        raise


async def _idempotency_user(request: Request) -> AsyncIterator[IdempotencyClaim]:
    claims = state_of(request).jwt.verify(bearer_token(request), "access")
    claim_ = await _claim(request, f"user:{claims['sub']}")
    try:
        yield claim_
    except BaseException as exc:
        await claim_.fail(exc)
        raise


async def _idempotency_device(request: Request) -> AsyncIterator[IdempotencyClaim]:
    claims = state_of(request).jwt.verify(bearer_token(request), "access", error_code="DEVICE_UNAUTHORISED")
    if claims.get("kind") != "device":
        raise AppError("DEVICE_UNAUTHORISED")
    claim_ = await _claim(request, f"device:{claims['sub']}")
    try:
        yield claim_
    except BaseException as exc:
        await claim_.fail(exc)
        raise


IdemAnon = Annotated[IdempotencyClaim, Depends(_idempotency_anon, scope="function")]
IdemDevice = Annotated[IdempotencyClaim, Depends(_idempotency_device, scope="function")]
IdemUser = Annotated[IdempotencyClaim, Depends(_idempotency_user, scope="function")]
