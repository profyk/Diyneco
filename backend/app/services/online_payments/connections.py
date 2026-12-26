"""A property's account at a payment provider (D121)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit, write_platform_audit
from app.core.config import Settings
from app.core.errors import AppError
from app.core.state import Keyring
from app.db.session import TenantContext, UnitOfWork
from app.models.online_payments import GuestPayment, GuestRefund, PaymentConnection, PaymentProviderSwitch
from app.models.rates import BookingPaymentAttempt
from app.notifications.email import Mailer
from app.payments import registry
from app.payments.base import Plugin, Provider, ProviderStatus
from app.repositories.hotels import HotelRepository
from app.services.pricing import money

USES = ("stays", "restaurant", "bookings")


class Deps(Protocol):
    """What these services need of the API's state; the worker brings its own."""

    @property
    def settings(self) -> Settings: ...
    @property
    def keyring(self) -> Keyring: ...
    @property
    def mailer(self) -> Mailer: ...


def _context(connection_id: uuid.UUID) -> str:
    return f"payment_connection:{connection_id}"


async def _switches(s: AsyncSession) -> dict[str, PaymentProviderSwitch]:
    return {p.name: p for p in (await s.execute(select(PaymentProviderSwitch))).scalars()}


async def current(s: AsyncSession, ctx: TenantContext, *, lock: bool = False) -> PaymentConnection | None:
    q = select(PaymentConnection).where(
        PaymentConnection.hotel_id == ctx.hotel_id, PaymentConnection.disconnected_at.is_(None)
    )
    return (await s.execute(q.with_for_update() if lock else q)).scalar_one_or_none()


async def by_id(s: AsyncSession, ctx: TenantContext, connection_id: uuid.UUID) -> PaymentConnection:
    return (
        await s.execute(
            select(PaymentConnection).where(
                PaymentConnection.hotel_id == ctx.hotel_id, PaymentConnection.id == connection_id
            )
        )
    ).scalar_one()


async def usable(
    st: Deps, s: AsyncSession, ctx: TenantContext, use: str, currency: str
) -> PaymentConnection | None:
    """The connection guests can pay through now, for stays, the restaurant or bookings."""
    c = await current(s, ctx)
    if c is None or not getattr(c, f"for_{use}"):
        return None
    plugin = registry.PLUGINS.get(c.provider)
    switch = (await _switches(s)).get(c.provider)
    if plugin is None or switch is None or not switch.enabled:
        return None
    # A test account moves no money, so it must never settle a real bill.
    if (plugin.sandbox or c.test_mode) and st.settings.app_env == "production":
        return None
    return c if not plugin.currencies or currency in plugin.currencies else None


async def _credentials(st: Deps, c: PaymentConnection) -> dict[str, str]:
    if c.credentials_enc is None:
        raise AppError("INVALID_TRANSITION", "This payment account was disconnected.")
    plain = await st.keyring.decrypt(str(c.hotel_id), c.credentials_enc, _context(c.id))
    return dict(json.loads(plain))


async def provider_for(st: Deps, c: PaymentConnection) -> Provider:
    return registry.get(c.provider).connect(st.settings, await _credentials(st, c), c.test_mode, None)


async def payment_status(
    st: Deps, c: PaymentConnection, ref: str, currency: str, created_at: datetime
) -> ProviderStatus:
    status = await (await provider_for(st, c)).fetch_status(ref, currency)
    # Nobody closes an abandoned test page, so it ends by itself.
    old = datetime.now(UTC) - created_at > timedelta(minutes=30)
    if status.status == "pending" and registry.get(c.provider).sandbox and old:
        return ProviderStatus(status="expired")
    return status


# --- What the settings screen shows ---------------------------------------------------------


def return_url(st: Deps) -> str:
    return f"{(st.settings.marketplace_url or 'http://localhost:3007').rstrip('/')}/pay/return"


def _plugin_payload(p: Plugin, switch: PaymentProviderSwitch | None, works: bool) -> dict[str, Any]:
    return {
        "name": p.name,
        "label": p.label,
        "description": p.description,
        "sandbox": p.sandbox,
        "available": works and switch is not None and switch.enabled,
        "note": None
        if switch is None or switch.enabled
        else (switch.note or "Diyneco has paused this provider for now."),
        "methods": [{"key": m.key, "label": m.label, "help": m.help} for m in p.methods],
        "fields": [
            {
                "key": f.key,
                "label": f.label,
                "help": f.help,
                "secret": f.secret,
                "required": f.required,
                "options": [{"value": v, "label": text_} for v, text_ in f.options],
            }
            for f in p.fields
        ],
        "steps": list(p.steps),
    }


def _payload(st: Deps, c: PaymentConnection) -> dict[str, Any]:
    plugin = registry.get(c.provider)
    webhooks = any(f.key == "webhook_secret" for f in plugin.fields)
    api = str(st.settings.api_base_url or "http://localhost:8000").rstrip("/")
    blocked = (c.test_mode or plugin.sandbox) and st.settings.app_env == "production"
    return {
        "id": c.id,
        "provider": c.provider,
        "label": plugin.label,
        "test_mode": c.test_mode,
        "taking_payments": not blocked,
        "credentials": c.shown,
        "methods": c.methods,
        **{f"for_{u}": getattr(c, f"for_{u}") for u in USES},
        "webhook_url": f"{api}/api/v1/online-payments/webhooks/{c.id}" if webhooks else None,
        "checked_at": c.checked_at,
        "last_problem": c.last_problem,
        "connected_at": c.created_at,
    }


async def overview(st: Deps, uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    s = uow.session
    repo = HotelRepository(s, ctx)
    hotel, settings = await repo.get(), await repo.get_settings()
    if hotel is None or settings is None:
        raise AppError("NOT_FOUND")
    switches = await _switches(s)
    c = await current(s, ctx)
    return {
        "return_url": return_url(st),
        "providers": [
            _plugin_payload(p, switches.get(p.name), p.works_in(hotel.country, settings.currency))
            for p in registry.allowed(st.settings)
        ],
        "connection": _payload(st, c) if c else None,
    }


# --- Connecting -----------------------------------------------------------------------------


def _clean(plugin: Plugin, given: dict[str, str | None], kept: dict[str, str]) -> dict[str, str]:
    """The keys to store. A secret left empty keeps the stored one, which is never shown."""
    known = {f.key: f for f in plugin.fields}
    if set(given) - set(known):
        raise AppError("VALIDATION_FAILED", "This provider does not use one of these fields.")
    out: dict[str, str] = {}
    problems = []
    for key, f in known.items():
        value = (given.get(key) or "").strip() or (kept.get(key, "") if f.secret else "")
        if value and f.options and value not in {v for v, _ in f.options}:
            problems.append({"field": key, "problem": f"Choose the {f.label.lower()} from the list."})
        elif not value and f.required:
            problems.append({"field": key, "problem": f"Enter the {f.label.lower()}."})
        elif value:
            out[key] = value
    if problems:
        raise AppError("VALIDATION_FAILED", "Check the highlighted fields.", details={"fields": problems})
    return out


def _methods(plugin: Plugin, wanted: list[str]) -> list[str]:
    methods = [m.key for m in plugin.methods if m.key in set(wanted)]
    if not methods or len(methods) != len(set(wanted)):
        raise AppError("VALIDATION_FAILED", "Choose at least one of this provider's payment methods.")
    return methods


async def connect(st: Deps, uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    """Checks the keys with the provider, then stores them encrypted."""
    s = uow.session
    plugin = registry.get(body["provider"])
    view = await overview(st, uow, ctx)
    offered = next((p for p in view["providers"] if p["name"] == plugin.name), None)
    if offered is None or not offered["available"]:
        raise AppError("INVALID_TRANSITION", f"{plugin.label} is not available for this property.")
    old = await current(s, ctx, lock=True)
    same = old is not None and old.provider == plugin.name
    kept = await _credentials(st, old) if old is not None and same else {}
    credentials = _clean(plugin, body["credentials"], kept)
    # Other keys mean another account, whose payments and refunds are separate.
    same = same and kept.get("client_id") == credentials.get("client_id")
    if kept and not same:
        credentials = _clean(plugin, body["credentials"], {})
    values = {
        "test_mode": plugin.sandbox or body["test_mode"] or plugin.is_test_account(credentials),
        "methods": _methods(plugin, body["methods"]),
        "shown": plugin.shown(credentials),
        "checked_at": datetime.now(UTC),
        "last_problem": None,
        **{f"for_{u}": body[f"for_{u}"] for u in USES},
    }
    if old is not None and same and old.test_mode != values["test_mode"]:
        raise AppError("INVALID_TRANSITION", "Disconnect first to change between a test and a live account.")
    await plugin.connect(st.settings, credentials, values["test_mode"], None).check()
    if old is not None and not same:
        await _disconnect(s, ctx, old)
    connection_id = (
        old.id if old is not None and same else (await s.execute(select(func.app.uuid_v7()))).scalar_one()
    )
    values["credentials_enc"] = await st.keyring.encrypt(
        str(ctx.hotel_id), json.dumps(credentials).encode(), _context(connection_id)
    )
    if same:
        await s.execute(
            update(PaymentConnection)
            .where(PaymentConnection.hotel_id == ctx.hotel_id, PaymentConnection.id == connection_id)
            .values(updated_at=datetime.now(UTC), **values)
        )
    else:
        await s.execute(
            insert(PaymentConnection).values(
                id=connection_id,
                hotel_id=ctx.hotel_id,
                provider=plugin.name,
                created_by=ctx.actor_id,
                **values,
            )
        )
    await write_audit(
        s, ctx, "payment_account.connected", "payment_connection", connection_id,
        new_value={"provider": plugin.name, "test_mode": values["test_mode"], "methods": values["methods"]},
    )  # fmt: skip
    s.expire_all()
    return await overview(st, uow, ctx)


async def change(st: Deps, uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    """Which bills guests may pay online, and how."""
    s = uow.session
    c = await current(s, ctx, lock=True)
    if c is None:
        raise AppError("NOT_FOUND")
    new = {f"for_{u}": body[f"for_{u}"] for u in USES}
    new["methods"] = _methods(registry.get(c.provider), body["methods"])
    old = {k: getattr(c, k) for k in new}
    await s.execute(
        update(PaymentConnection)
        .where(PaymentConnection.hotel_id == ctx.hotel_id, PaymentConnection.id == c.id)
        .values(updated_at=datetime.now(UTC), **new)
    )
    await write_audit(
        s, ctx, "payment_account.changed", "payment_connection", c.id, old_value=old, new_value=new
    )
    s.expire_all()
    return await overview(st, uow, ctx)


async def check(st: Deps, uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    c = await current(uow.session, ctx)
    if c is None:
        raise AppError("NOT_FOUND")
    problem = None
    try:
        await (await provider_for(st, c)).check()
    except AppError as exc:
        problem = exc.message[:300]
    await note_problem(uow.session, ctx, c.id, problem)
    uow.session.expire_all()
    return await overview(st, uow, ctx)


async def note_problem(
    s: AsyncSession, ctx: TenantContext, connection_id: uuid.UUID, problem: str | None
) -> None:
    await s.execute(
        update(PaymentConnection)
        .where(PaymentConnection.hotel_id == ctx.hotel_id, PaymentConnection.id == connection_id)
        .values(checked_at=datetime.now(UTC), last_problem=problem)
    )


async def disconnect(st: Deps, uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    c = await current(uow.session, ctx, lock=True)
    if c is None:
        raise AppError("NOT_FOUND")
    await _disconnect(uow.session, ctx, c)
    uow.session.expire_all()
    return await overview(st, uow, ctx)


async def _disconnect(s: AsyncSession, ctx: TenantContext, c: PaymentConnection) -> None:
    """Erases the keys. Refused while money is on its way: without them nobody could see it."""
    for model, waiting in (
        (GuestPayment, ("pending",)),
        (BookingPaymentAttempt, ("pending",)),
        (GuestRefund, ("requested", "queued", "sent")),
    ):
        busy = (
            await s.execute(
                select(model.id)
                .where(model.hotel_id == ctx.hotel_id, model.connection_id == c.id, model.status.in_(waiting))
                .limit(1)
            )
        ).first()
        if busy is not None:
            raise AppError(
                "INVALID_TRANSITION",
                "A payment or refund is still under way. Turn the uses off, wait for it to finish, "
                "then disconnect.",
            )
    now = datetime.now(UTC)
    await s.execute(
        update(PaymentConnection)
        .where(PaymentConnection.hotel_id == ctx.hotel_id, PaymentConnection.id == c.id)
        .values(disconnected_at=now, credentials_enc=None, updated_at=now)
    )
    await write_audit(
        s, ctx, "payment_account.disconnected", "payment_connection", c.id, old_value={"provider": c.provider}
    )


# --- The admin panel ------------------------------------------------------------------------


async def admin_overview(st: Deps, s: AsyncSession) -> dict[str, Any]:
    switches = await _switches(s)
    rows = (await s.execute(text("SELECT * FROM app.admin_payment_connections()"))).mappings().all()
    return {
        "providers": [
            {
                "name": p.name,
                "label": p.label,
                "description": p.description,
                "sandbox": p.sandbox,
                "countries": list(p.countries),
                "currencies": list(p.currencies),
                "enabled": switches[p.name].enabled if p.name in switches else False,
                "note": switches[p.name].note if p.name in switches else None,
                "connections": sum(r["provider"] == p.name for r in rows),
            }
            for p in registry.allowed(st.settings)
        ],
        "connections": [
            {
                **{k: r[k] for k in r if k not in ("hotel_id", "hotel_name", "paid_minor", "currency")},
                "property_id": r["hotel_id"],
                "property": r["hotel_name"],
                "paid": money(r["paid_minor"], r["currency"]),
            }
            for r in rows
        ],
    }


async def switch(
    st: Deps, uow: UnitOfWork, actor: dict[str, Any], name: str, enabled: bool, note: str | None
) -> dict[str, Any]:
    """Pauses a provider everywhere, for example while it has an outage. Payments already under
    way still settle and refunds still go out."""
    registry.get(name)
    await uow.session.execute(
        update(PaymentProviderSwitch)
        .where(PaymentProviderSwitch.name == name)
        .values(
            enabled=enabled,
            note=None if enabled else note,
            updated_by=actor["actor_id"],
            updated_at=datetime.now(UTC),
        )
    )
    await write_platform_audit(
        uow.session,
        **actor,
        action="payment_provider.enabled" if enabled else "payment_provider.paused",
        entity_type="payment_provider",
        entity_id=None,
        new_value={"provider": name, "note": note},
    )
    uow.session.expire_all()
    return await admin_overview(st, uow.session)
