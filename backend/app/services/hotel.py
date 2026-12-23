"""Hotel profile and settings. Writes are optimistic (ETag = version) and audited; settings
changes are audited one entry per field."""

from __future__ import annotations

import uuid
import zoneinfo
from datetime import time
from typing import Any

from sqlalchemy import text

from app.audit.writer import write_audit
from app.core.countries import country as country_of
from app.core.countries import tax_id_ok
from app.core.currencies import is_supported
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork
from app.integrations.storage import Storage, hotel_key
from app.models.tenancy import Hotel, HotelSettings
from app.realtime.outbox import emit, hotel_channel
from app.repositories.hotels import HotelRepository
from app.services import countries

# API field -> (column, kind). Money fields arrive as {"amount_minor", "currency"}.
SETTINGS_FIELDS: dict[str, tuple[str, str]] = {
    "timezone": ("timezone", "plain"),
    "currency": ("currency", "plain"),
    "vat_registered": ("vat_registered", "plain"),
    "vat_number": ("vat_number", "plain"),
    "vat_rate_bp": ("vat_rate_bp", "plain"),
    "accommodation_rates_include_vat": ("accommodation_rates_include_vat", "plain"),
    "menu_prices_include_vat": ("menu_prices_include_vat", "plain"),
    "room_charging_enabled": ("room_charging_enabled", "plain"),
    "guest_phones_enabled": ("guest_phones_enabled", "plain"),
    "room_charge_auto_approve_limit": ("room_charge_auto_limit_minor", "money"),
    "room_service_fee": ("room_service_fee_minor", "money"),
    "checkout_override_allowed": ("checkout_override_allowed", "plain"),
    "room_status_after_checkout": ("room_status_after_checkout", "plain"),
    "checkout_time": ("checkout_time", "time"),
    "wifi_name": ("wifi_name", "plain"),
    "info_pages": ("info_pages", "plain"),
    "invoice_prefix": ("invoice_prefix", "plain"),
    "abridged_invoice_max": ("abridged_invoice_max_minor", "money"),
    "guest_data_retention_days": ("guest_data_retention_days", "plain"),
    "guest_id_number_enabled": ("guest_id_number_enabled", "plain"),
    "locale": ("locale", "plain"),
    "tax_label": ("tax_label", "plain"),
}

HOTEL_FIELDS = ("name", "legal_name", "address", "phone", "email", "property_type", "room_count", "website")


def parse_if_match(header: str | None) -> int:
    """PATCH requires If-Match; missing or malformed counts as stale (DECISIONS)."""
    if not header:
        raise AppError("PRECONDITION_FAILED", "Send If-Match with the ETag you loaded.")
    tag = header.strip()
    if tag.startswith("W/"):
        tag = tag[2:]
    tag = tag.strip('"')
    if not tag.isdigit():
        raise AppError("PRECONDITION_FAILED")
    return int(tag)


def etag(version: int) -> str:
    return f'"{version}"'


def money(amount_minor: int, currency: str) -> dict[str, Any]:
    return {"amount_minor": amount_minor, "currency": currency}


def settings_payload(st: HotelSettings) -> dict[str, Any]:
    return {
        "timezone": st.timezone,
        "currency": st.currency,
        "vat_registered": st.vat_registered,
        "vat_number": st.vat_number,
        "vat_rate_bp": st.vat_rate_bp,
        "accommodation_rates_include_vat": st.accommodation_rates_include_vat,
        "menu_prices_include_vat": st.menu_prices_include_vat,
        "room_charging_enabled": st.room_charging_enabled,
        "guest_phones_enabled": st.guest_phones_enabled,
        "room_charge_auto_approve_limit": money(st.room_charge_auto_limit_minor, st.currency),
        "room_service_fee": money(st.room_service_fee_minor, st.currency),
        "checkout_override_allowed": st.checkout_override_allowed,
        "room_status_after_checkout": st.room_status_after_checkout,
        "checkout_time": st.checkout_time.strftime("%H:%M"),
        "wifi_name": st.wifi_name,
        "info_pages": st.info_pages,
        "invoice_prefix": st.invoice_prefix,
        "abridged_invoice_max": money(st.abridged_invoice_max_minor, st.currency),
        "guest_data_retention_days": st.guest_data_retention_days,
        "guest_id_number_enabled": st.guest_id_number_enabled,
        "locale": st.locale,
        "tax_label": st.tax_label,
    }


async def hotel_payload(repo: HotelRepository, hotel: Hotel, storage: Storage, bucket: str) -> dict[str, Any]:
    current = await repo.current_subscription()
    return {
        "id": hotel.id,
        "name": hotel.name,
        "legal_name": hotel.legal_name,
        "slug": hotel.slug,
        "code": hotel.code,
        "status": hotel.status,
        "address": hotel.address,
        "phone": hotel.phone,
        "email": hotel.email,
        "logo_url": await storage.signed_download(bucket, hotel.logo_path) if hotel.logo_path else None,
        "country": hotel.country,
        "data_region": hotel.data_region,
        "property_type": hotel.property_type,
        "room_count": hotel.room_count,
        "website": hotel.website,
        "plan": {
            "code": current[1].code if current[1] else None,
            "name": current[1].name if current[1] else None,
            "subscription_status": current[0].status,
        }
        if current
        else None,
        "created_at": hotel.created_at,
        "version": hotel.version,
    }


async def get_hotel(st: AppState, uow: UnitOfWork, ctx: TenantContext) -> tuple[dict[str, Any], int]:
    repo = HotelRepository(uow.session, ctx)
    hotel = await repo.get()
    if hotel is None:
        raise AppError("NOT_FOUND")
    return await hotel_payload(repo, hotel, st.storage, st.settings.storage_bucket_assets), hotel.version


async def patch_hotel(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, expected_version: int, changes: dict[str, Any]
) -> tuple[dict[str, Any], int]:
    repo = HotelRepository(uow.session, ctx)
    before = await repo.get()
    if before is None:
        raise AppError("NOT_FOUND")
    if changes.get("address") is not None:
        changes["address"] = countries.checked_address(
            before.country, changes["address"], require_region=False
        )
    old = {k: getattr(before, k) for k in changes}
    updated = await repo.update(expected_version, changes)
    if updated is None:
        raise AppError("PRECONDITION_FAILED")
    if changes:
        await write_audit(
            uow.session, ctx, "hotel.update", "hotel", ctx.hotel_id, old_value=old, new_value=changes
        )
        await emit(
            uow.session,
            ctx,
            "HOTEL_UPDATED",
            [hotel_channel(ctx.hotel_id, "ops")],
            {"hotel_id": str(ctx.hotel_id), "version": updated.version},
        )
    payload = await hotel_payload(repo, updated, st.storage, st.settings.storage_bucket_assets)
    return payload, updated.version


async def get_settings(uow: UnitOfWork, ctx: TenantContext) -> tuple[dict[str, Any], int]:
    st = await HotelRepository(uow.session, ctx).get_settings()
    if st is None:
        raise AppError("NOT_FOUND")
    return settings_payload(st), st.version


# Amounts are stored without conversion, so the currency may change only before any money
# has been recorded; the hotel's configured prices move to the new currency with it (D57).
_MONEY_RECORDED = text(
    "SELECT EXISTS (SELECT 1 FROM app.folios WHERE hotel_id = :h) "
    "OR EXISTS (SELECT 1 FROM app.orders WHERE hotel_id = :h) "
    "OR EXISTS (SELECT 1 FROM app.payments WHERE hotel_id = :h)"
)


async def _change_currency(uow: UnitOfWork, ctx: TenantContext, currency: str) -> None:
    s = uow.session
    if (await s.execute(_MONEY_RECORDED, {"h": ctx.hotel_id})).scalar_one():
        raise _field_error(
            "currency",
            "The currency can only change before the first guest is checked in or the first order is placed.",
            "INVALID_TRANSITION",
        )
    for table in ("room_types", "menu_items"):
        await s.execute(
            text(f"UPDATE app.{table} SET currency = :c WHERE hotel_id = :h"),  # noqa: S608 - fixed names
            {"c": currency, "h": ctx.hotel_id},
        )


def _field_error(field: str, problem: str, code: str = "VALIDATION_FAILED") -> AppError:
    return AppError(
        code, problem, details={"fields": [{"field": field, "problem": problem, "type": "value_error"}]}
    )


def _to_column_values(
    current: HotelSettings, changes: dict[str, Any], country_code: str | None = None
) -> dict[str, Any]:
    values: dict[str, Any] = {}
    currency = changes.get("currency") or current.currency
    if not is_supported(currency):
        raise _field_error("currency", "That currency is not supported.")
    for api_field, raw in changes.items():
        column, kind = SETTINGS_FIELDS[api_field]
        if kind == "money":
            if raw["currency"] != currency:
                raise _field_error(api_field, "Currency must match the hotel currency.", "AMOUNT_INVALID")
            values[column] = raw["amount_minor"]
        elif kind == "time":
            values[column] = raw if isinstance(raw, time) else time.fromisoformat(raw)
        else:
            values[column] = raw
    if "timezone" in values:
        try:
            zoneinfo.ZoneInfo(values["timezone"])
        except (zoneinfo.ZoneInfoNotFoundError, ValueError) as exc:
            raise _field_error("timezone", "Unknown time zone.") from exc
    vat_registered = values.get("vat_registered", current.vat_registered)
    vat_number = values.get("vat_number", current.vat_number)
    if vat_registered and not vat_number:
        raise _field_error("vat_number", "A tax-registered hotel needs its registration number.")
    if values.get("vat_number"):
        values["vat_number"] = values["vat_number"].strip().upper()
        if not tax_id_ok(country_code, values["vat_number"]):
            c = country_of(country_code)
            label = c.tax_id_label if c else "tax number"
            raise _field_error("vat_number", f"That does not look like a valid {label}.")
    return values


async def patch_settings(
    uow: UnitOfWork, ctx: TenantContext, expected_version: int, changes: dict[str, Any]
) -> tuple[dict[str, Any], int]:
    repo = HotelRepository(uow.session, ctx)
    current = await repo.get_settings()
    if current is None:
        raise AppError("NOT_FOUND")
    if current.version != expected_version:
        raise AppError("PRECONDITION_FAILED")
    before = settings_payload(current)
    hotel = await repo.get()
    values = _to_column_values(current, changes, hotel.country if hotel else None)
    if values.get("currency", current.currency) != current.currency:
        await _change_currency(uow, ctx, values["currency"])
    updated = await repo.update_settings(expected_version, values)
    if updated is None:
        raise AppError("PRECONDITION_FAILED")
    after = settings_payload(updated)
    changed = [f for f in changes if before[f] != after[f]]
    for f in changed:
        await write_audit(
            uow.session,
            ctx,
            "settings.update",
            "hotel_settings",
            ctx.hotel_id,
            old_value={f: before[f]},
            new_value={f: after[f]},
        )
    if changes and not changed:
        # Saved without changes: the defaults were reviewed and kept (onboarding, D25).
        await write_audit(
            uow.session,
            ctx,
            "settings.reviewed",
            "hotel_settings",
            ctx.hotel_id,
            new_value={"fields": sorted(changes)},
        )
    if changed:
        await emit(
            uow.session,
            ctx,
            "SETTINGS_UPDATED",
            [hotel_channel(ctx.hotel_id, "ops")],
            {"hotel_id": str(ctx.hotel_id), "fields": changed, "version": updated.version},
        )
    return after, updated.version


# --- Logo ----------------------------------------------------------------------------------

LOGO_TYPES = {"image/png": "png", "image/jpeg": "jpg", "image/svg+xml": "svg"}
LOGO_MAX_BYTES = 2 * 1024 * 1024


async def start_logo_upload(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, content_type: str, size_bytes: int
) -> dict[str, Any]:
    """Points the hotel at a new object key and returns a signed URL to upload it to. The
    key is built from the tenant context, never from the request."""
    if content_type not in LOGO_TYPES:
        raise _field_error("content_type", "Upload a PNG, JPEG or SVG file.")
    if size_bytes > LOGO_MAX_BYTES:
        raise _field_error("size_bytes", "The logo must be 2 MB or smaller.")
    repo = HotelRepository(uow.session, ctx)
    hotel = await repo.get()
    if hotel is None:
        raise AppError("NOT_FOUND")
    key = hotel_key(ctx.hotel_id, "logo", f"{uuid.uuid4()}.{LOGO_TYPES[content_type]}")
    bucket = st.settings.storage_bucket_assets
    upload = await st.storage.signed_upload(bucket, key, content_type, LOGO_MAX_BYTES)
    updated = await repo.update(hotel.version, {"logo_path": key})
    if updated is None:
        raise AppError("PRECONDITION_FAILED")
    await write_audit(
        uow.session,
        ctx,
        "hotel.logo",
        "hotel",
        ctx.hotel_id,
        old_value={"logo_path": hotel.logo_path},
        new_value={"logo_path": key},
    )
    await emit(
        uow.session,
        ctx,
        "HOTEL_UPDATED",
        [hotel_channel(ctx.hotel_id, "ops")],
        {"hotel_id": str(ctx.hotel_id), "version": updated.version},
    )
    return {
        "upload_url": upload.url,
        "method": upload.method,
        "headers": upload.headers,
        "expires_at": upload.expires_at,
        "max_bytes": LOGO_MAX_BYTES,
    }


# --- Onboarding ----------------------------------------------------------------------------

ONBOARDING_STEPS: list[tuple[str, str]] = [
    ("account", "Verify your email"),
    ("hotel_profile", "Hotel profile"),
    ("settings", "Operational settings"),
    ("room_types", "Room types"),
    ("rooms", "Rooms"),
    ("menu", "Menu"),
    ("kitchen_stations", "Kitchen stations"),
    ("devices", "Kitchen displays"),
    ("staff_invites", "Invite staff"),
    ("tablet_pairing", "Pair room tablets"),
    ("room_charging", "Room charging"),
]

_ONBOARDING_SQL = """
SELECT
  EXISTS (SELECT 1 FROM app.hotel_users hu JOIN app.users u ON u.id = hu.user_id
          JOIN app.user_roles ur ON ur.hotel_user_id = hu.id JOIN app.roles r ON r.id = ur.role_id
          WHERE hu.hotel_id = :h AND r.hotel_id IS NULL AND r.code = 'hotel_owner'
            AND u.email_verified_at IS NOT NULL) AS account,
  EXISTS (SELECT 1 FROM app.hotels WHERE id = :h AND phone IS NOT NULL
            AND address IS NOT NULL AND address <> '{}'::jsonb) AS hotel_profile,
  EXISTS (SELECT 1 FROM app.audit_logs WHERE hotel_id = :h
            AND action IN ('settings.update', 'settings.reviewed')) AS settings,
  EXISTS (SELECT 1 FROM app.room_types WHERE hotel_id = :h AND deleted_at IS NULL) AS room_types,
  EXISTS (SELECT 1 FROM app.rooms WHERE hotel_id = :h AND deleted_at IS NULL) AS rooms,
  EXISTS (SELECT 1 FROM app.menu_items WHERE hotel_id = :h) AS menu,
  EXISTS (SELECT 1 FROM app.kitchen_stations WHERE hotel_id = :h AND is_active) AS kitchen_stations,
  EXISTS (SELECT 1 FROM app.devices WHERE hotel_id = :h AND kind = 'kitchen'
            AND status <> 'revoked') AS devices,
  (EXISTS (SELECT 1 FROM app.invitations WHERE hotel_id = :h)
   OR (SELECT count(*) FROM app.hotel_users WHERE hotel_id = :h) > 1) AS staff_invites,
  EXISTS (SELECT 1 FROM app.devices WHERE hotel_id = :h AND kind = 'guest'
            AND status <> 'revoked') AS tablet_pairing,
  EXISTS (SELECT 1 FROM app.audit_logs WHERE hotel_id = :h
            AND action IN ('settings.update', 'settings.reviewed')
            AND (new_value ?| ARRAY['room_charging_enabled', 'room_charge_auto_approve_limit']
                 OR new_value->'fields' ?| ARRAY['room_charging_enabled', 'room_charge_auto_approve_limit'])
         ) AS room_charging
"""


async def onboarding(uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    """The 11 setup steps (API spec). Settings and room charging count as done once someone
    has reviewed and saved them, since their defaults are valid values (DECISIONS D25)."""
    row = (await uow.session.execute(text(_ONBOARDING_SQL), {"h": ctx.hotel_id})).mappings().one()
    steps = [{"key": key, "title": title, "done": bool(row[key])} for key, title in ONBOARDING_STEPS]
    pending = [s["key"] for s in steps if not s["done"]]
    return {
        "steps": steps,
        "next_step": pending[0] if pending else None,
        "completed": len(steps) - len(pending),
        "total": len(steps),
    }
