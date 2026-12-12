"""A property's marketplace listing and its verification, from the hotel's side (D99).

The hotel fills in its business profile, uploads verification documents, describes the
property, lists room types and photos, and submits a verification case. Diyneco staff review it
(services/verification.py). Only an active hotel whose case is approved and whose listing is
published and not suspended appears in the marketplace, through `listing_properties`, which
`refresh_projection` rebuilds from these tables after every relevant change.

Email verification at signup and this verification are different things: an emailed code
proves an address; this proves a business and a property.
"""

from __future__ import annotations

import hashlib
import uuid
from datetime import UTC, date, datetime
from typing import Any

from fastapi.encoders import jsonable_encoder
from sqlalchemy import delete, select
from sqlalchemy import text as sql
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.integrations.storage import hotel_key
from app.models.domain import RoomType
from app.models.listings import (
    BusinessProfile,
    ListingProfile,
    ListingProperty,
    Market,
    PropertyDocument,
    PropertyImage,
    VerificationCase,
    VerificationCheck,
)
from app.models.tenancy import Hotel, HotelSettings
from app.realtime.outbox import emit
from app.repositories.hotels import HotelRepository
from app.repositories.listings import ListingRepository
from app.services.admin import OWNER_EMAILS_SQL

DOC_TYPES = {"application/pdf": "pdf", "image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}
DOC_MAX_BYTES = 10 * 1024 * 1024
IMAGE_TYPES = {"image/jpeg": "jpg", "image/webp": "webp"}
IMAGE_MAX_BYTES = 10 * 1024 * 1024
MAX_IMAGES = 120
MIN_PHOTOS = 3
NEEDS_REGISTRATION_NUMBER = {"private_company", "public_company", "close_corporation", "non_profit", "trust"}
# Changes to these mean a different business: the case goes back to review (D99).
IDENTITY_FIELDS = ("registered_name", "registration_number", "business_type")
BUSINESS_FIELDS = (
    "registered_name",
    "trading_name",
    "registration_number",
    "business_type",
    "tax_number",
    "business_email",
    "business_phone",
    "rep_name",
    "rep_position",
    "rep_email",
    "rep_phone",
)
LISTING_FIELDS = (
    "headline",
    "description",
    "amenities",
    "languages",
    "check_in_from",
    "check_in_until",
    "check_out_until",
    "house_rules",
    "children_allowed",
    "pets_allowed",
    "smoking_allowed",
    "latitude",
    "longitude",
)
CASE_STATUS_TEXT = {
    "draft": "Not submitted yet",
    "submitted": "Submitted, waiting for review",
    "under_review": "Being reviewed by Diyneco",
    "more_info_required": "Diyneco needs more information",
    "approved": "Verified",
    "rejected": "Not approved",
    "suspended": "Suspended",
    "expired": "Verification expired",
}
MAGIC = {
    "application/pdf": (b"%PDF-",),
    "image/jpeg": (b"\xff\xd8\xff",),
    "image/png": (b"\x89PNG\r\n\x1a\n",),
    "image/webp": (b"RIFF",),
}


def _field_error(field: str, problem: str) -> AppError:
    return AppError(
        "VALIDATION_FAILED",
        problem,
        details={"fields": [{"field": field, "problem": problem, "type": "value_error"}]},
    )


def id_number_context(hotel_id: uuid.UUID) -> str:
    return f"business_profiles.rep_id_number:{hotel_id}"


async def _hotel(uow: UnitOfWork, ctx: TenantContext) -> Hotel:
    hotel = await HotelRepository(uow.session, ctx).get()
    if hotel is None:
        raise AppError("NOT_FOUND")
    return hotel


async def _settings(uow: UnitOfWork, ctx: TenantContext) -> HotelSettings:
    s = (
        await uow.session.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    return s


# --- Payloads ------------------------------------------------------------------------------


def business_payload(b: BusinessProfile | None) -> dict[str, Any]:
    out: dict[str, Any] = {f: getattr(b, f) if b else None for f in BUSINESS_FIELDS}
    out["has_rep_id_number"] = bool(b and b.rep_id_number_enc)
    out["version"] = b.version if b else 0
    return out


def listing_payload(lp: ListingProfile | None) -> dict[str, Any]:
    out: dict[str, Any] = {f: getattr(lp, f) if lp else None for f in LISTING_FIELDS}
    out["amenities"] = list(lp.amenities) if lp else []
    out["languages"] = list(lp.languages) if lp else []
    for flag, default in (("children_allowed", True), ("pets_allowed", False), ("smoking_allowed", False)):
        if out[flag] is None:
            out[flag] = default
    out["published"] = bool(lp and lp.published)
    out["published_at"] = lp.published_at if lp else None
    out["moderation_status"] = lp.moderation_status if lp else "clear"
    out["moderation_reason"] = lp.moderation_reason if lp else None
    out["version"] = lp.version if lp else 0
    return out


def document_payload(d: PropertyDocument) -> dict[str, Any]:
    return {
        "id": d.id,
        "kind": d.kind,
        "file_name": d.file_name,
        "content_type": d.content_type,
        "size_bytes": d.size_bytes,
        "state": d.state,
        "refused_reason": d.refused_reason,
        "scan_status": d.scan_status,
        "review_status": d.review_status,
        "review_note": d.review_note,
        "reviewed_at": d.reviewed_at,
        "expires_on": d.expires_on,
        "created_at": d.created_at,
    }


def image_payload(i: PropertyImage, url: str | None) -> dict[str, Any]:
    return {
        "id": i.id,
        "room_type_id": i.room_type_id,
        "caption": i.caption,
        "area": i.area,
        "sort": i.sort,
        "url": url,
        "processed": bool(i.variants and "error" not in i.variants and "480" in i.variants),
        "refused": bool(i.variants and "error" in i.variants),
        "created_at": i.created_at,
    }


def case_payload(case: VerificationCase | None, checks: list[VerificationCheck]) -> dict[str, Any] | None:
    """What the hotel sees: status, dates and which checks are done. No internal score."""
    if case is None:
        return None
    return {
        "id": case.id,
        "status": case.status,
        "status_text": CASE_STATUS_TEXT[case.status],
        "submitted_at": case.submitted_at,
        "decided_at": case.decided_at,
        "decision_reason": case.decision_reason if case.status in ("rejected", "suspended") else None,
        "info_requested": case.info_requested if case.status == "more_info_required" else None,
        "reverify_on": case.reverify_on,
        "checks": [{"code": c.code, "status": c.status} for c in checks],
        "version": case.version,
    }


# --- Overview and readiness ----------------------------------------------------------------


async def _requirement_rows(uow: UnitOfWork, ctx: TenantContext, hotel: Hotel) -> list[dict[str, Any]]:
    repo = ListingRepository(uow.session, ctx)
    docs = await repo.documents()
    by_kind: dict[str, PropertyDocument] = {}
    for d in docs:
        if d.state == "uploaded":
            by_kind[d.kind] = d
    rows = []
    for r in await repo.requirements(hotel.country, hotel.property_type):
        found = by_kind.get(r.kind)
        rows.append(
            {
                "kind": r.kind,
                "label": r.label,
                "help": r.help,
                "required": r.required,
                "document": document_payload(found) if found else None,
            }
        )
    return rows


async def _readiness(uow: UnitOfWork, ctx: TenantContext, hotel: Hotel) -> list[dict[str, Any]]:
    """Every item a submission needs, each done or not, with what to fix."""
    repo = ListingRepository(uow.session, ctx)
    b = await repo.business()
    lp = await repo.listing()
    requirements = await _requirement_rows(uow, ctx, hotel)
    room_types = (
        (
            await uow.session.execute(
                select(RoomType).where(
                    RoomType.hotel_id == ctx.hotel_id,
                    RoomType.deleted_at.is_(None),
                    RoomType.listed.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    photos = [i for i in await repo.images() if not (i.variants and "error" in i.variants)]
    address = hotel.address or {}

    def item(code: str, ok: bool, text_: str) -> dict[str, Any]:
        return {"code": code, "done": ok, "text": text_}

    business_ok = bool(
        b
        and b.registered_name
        and b.business_type
        and (b.registration_number or b.business_type not in NEEDS_REGISTRATION_NUMBER)
        and (b.business_email or b.business_phone)
    )
    rep_ok = bool(b and b.rep_name and b.rep_position and (b.rep_email or b.rep_phone))
    missing_docs = [r["label"] for r in requirements if r["required"] and r["document"] is None]
    return [
        item(
            "business",
            business_ok,
            "Business details: registered name, type, registration number and a contact",
        ),
        item(
            "representative", rep_ok, "The person who represents the property: name, position and a contact"
        ),
        item(
            "address",
            bool(address.get("line1") and address.get("city")) and bool(lp and lp.latitude is not None),
            "The property's street address, town and its position on the map",
        ),
        item(
            "description",
            bool(lp and lp.description and lp.check_in_from and lp.check_out_until),
            "A description of the property and its check-in and check-out times",
        ),
        item(
            "rooms",
            any(rt.description and rt.max_adults for rt in room_types),
            "At least one room type to sell, with a description and the number of adults",
        ),
        item("photos", len(photos) >= MIN_PHOTOS, f"At least {MIN_PHOTOS} photos of the property"),
        item(
            "documents",
            not missing_docs,
            "Required documents" + (f": {', '.join(missing_docs)} still missing" if missing_docs else ""),
        ),
    ]


async def overview(st: AppState, uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    repo = ListingRepository(uow.session, ctx)
    hotel = await _hotel(uow, ctx)
    case = await repo.open_case() or await repo.latest_case()
    checks = await repo.checks(case.id) if case else []
    visible = (
        await uow.session.execute(
            select(ListingProperty.slug).where(ListingProperty.property_id == ctx.hotel_id)
        )
    ).scalar_one_or_none()
    return {
        "hotel": {"name": hotel.name, "status": hotel.status, "country": hotel.country, "slug": hotel.slug},
        "market_status": (
            await uow.session.execute(
                select(Market.marketplace_status).where(Market.country == hotel.country)
            )
        ).scalar_one_or_none()
        or "closed",
        "business": business_payload(await repo.business()),
        "listing": listing_payload(await repo.listing()),
        "requirements": await _requirement_rows(uow, ctx, hotel),
        "readiness": await _readiness(uow, ctx, hotel),
        "case": case_payload(case, checks),
        "live": visible is not None,
        "live_slug": visible,
    }


# --- Business profile ----------------------------------------------------------------------


async def put_business(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]
) -> dict[str, Any]:
    repo = ListingRepository(uow.session, ctx)
    before = await repo.business(for_update=True)
    if body.get("business_type") in NEEDS_REGISTRATION_NUMBER and not body.get("registration_number"):
        raise _field_error("registration_number", "Give the registration number of this type of business.")
    values: dict[str, Any] = {f: body.get(f) for f in BUSINESS_FIELDS}
    rep_id = body.get("rep_id_number")
    if rep_id:
        values["rep_id_number_enc"] = await st.keyring.encrypt(
            str(ctx.hotel_id), rep_id.upper().encode(), id_number_context(ctx.hotel_id)
        )
    elif body.get("clear_rep_id_number"):
        values["rep_id_number_enc"] = None
    if before is not None and body.get("expected_version") not in (None, before.version):
        raise AppError("PRECONDITION_FAILED")
    old = business_payload(before)
    after = await repo.upsert_business(values)
    new = business_payload(after)
    diff = {k: new[k] for k in new if k != "version" and old.get(k) != new[k]}
    if diff:
        await write_audit(
            uow.session,
            ctx,
            "listing.business_update",
            "business_profile",
            ctx.hotel_id,
            old_value={k: old.get(k) for k in diff},
            new_value=diff,
        )
    changed_identity = before is not None and any(old[f] != getattr(after, f) for f in IDENTITY_FIELDS)
    if changed_identity:
        await _back_to_review_after_change(st, uow, ctx, "The registered business details changed.")
    return business_payload(after)


async def _back_to_review_after_change(st: AppState, uow: UnitOfWork, ctx: TenantContext, why: str) -> None:
    """An approved property whose business identity changed is checked again before it stays
    listed (ownership changes, D99)."""
    repo = ListingRepository(uow.session, ctx)
    case = await repo.open_case(for_update=True)
    if case is None or case.status != "approved":
        return
    await repo.update_case(case.id, {"status": "under_review", "decided_at": None, "decided_by": None})
    await repo.reset_checks(case.id)
    await repo.add_event(
        case.id,
        {
            "actor_id": ctx.actor_id,
            "actor_kind": "hotel",
            "action": "reopened_after_change",
            "from_status": "approved",
            "to_status": "under_review",
            "note": why,
        },
    )
    await emit(
        uow.session,
        ctx,
        "VERIFICATION_UPDATED",
        ["platform"],
        {"hotel_id": str(ctx.hotel_id), "status": "under_review"},
    )
    await refresh_projection(uow, ctx)


# --- Listing profile -----------------------------------------------------------------------


async def put_listing(uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]) -> dict[str, Any]:
    repo = ListingRepository(uow.session, ctx)
    current = await repo.ensure_listing()
    expected = body.get("expected_version")
    if expected is not None and expected != current.version:
        raise AppError("PRECONDITION_FAILED")
    values = {f: body.get(f) for f in LISTING_FIELDS}
    values["amenities"] = sorted({a.strip().lower() for a in body.get("amenities") or [] if a.strip()})
    values["languages"] = sorted({a.strip() for a in body.get("languages") or [] if a.strip()})
    for flag, default in (("children_allowed", True), ("pets_allowed", False), ("smoking_allowed", False)):
        values[flag] = body.get(flag, default) if body.get(flag) is not None else default
    if (values["latitude"] is None) != (values["longitude"] is None):
        raise _field_error("latitude", "Give both latitude and longitude, or neither.")
    before = listing_payload(current)
    updated = await repo.update_listing(None, values)
    if updated is None:  # pragma: no cover - the row is locked above
        raise AppError("PRECONDITION_FAILED")
    after = listing_payload(updated)
    diff = {k: jsonable_encoder(after[k]) for k in LISTING_FIELDS if before[k] != after[k]}
    if diff:
        await write_audit(
            uow.session,
            ctx,
            "listing.update",
            "listing_profile",
            ctx.hotel_id,
            old_value={k: jsonable_encoder(before[k]) for k in diff},
            new_value=diff,
        )
    await refresh_projection(uow, ctx)
    return after


async def set_published(uow: UnitOfWork, ctx: TenantContext, published: bool) -> dict[str, Any]:
    """The hotel's own switch. Turning it on is allowed only once verification is approved;
    the listing shows only while everything else also holds (see refresh_projection)."""
    repo = ListingRepository(uow.session, ctx)
    lp = await repo.ensure_listing()
    if published:
        case = await repo.open_case()
        if case is None or case.status != "approved":
            raise AppError(
                "INVALID_TRANSITION", "The property can be published once Diyneco has verified it."
            )
        hotel = await _hotel(uow, ctx)
        if hotel.status != "active":
            raise AppError("INVALID_TRANSITION", "The property can be published once its account is active.")
    if lp.published == published:
        return listing_payload(lp)
    updated = await repo.update_listing(
        None, {"published": published, "published_at": datetime.now(UTC) if published else lp.published_at}
    )
    if updated is None:  # pragma: no cover - the row is locked above
        raise AppError("PRECONDITION_FAILED")
    await write_audit(
        uow.session,
        ctx,
        "listing.publish" if published else "listing.unpublish",
        "listing_profile",
        ctx.hotel_id,
        old_value={"published": lp.published},
        new_value={"published": published},
    )
    await refresh_projection(uow, ctx)
    return listing_payload(updated)


# --- Documents -----------------------------------------------------------------------------


async def start_document(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]
) -> dict[str, Any]:
    content_type = body["content_type"]
    if content_type not in DOC_TYPES or body["size_bytes"] > DOC_MAX_BYTES:
        raise _field_error("content_type", "Upload a PDF, JPEG, PNG or WebP file of 10 MB or less.")
    repo = ListingRepository(uow.session, ctx)
    key = hotel_key(ctx.hotel_id, "verification", f"{uuid.uuid4()}.{DOC_TYPES[content_type]}")
    doc = await repo.add_document(
        {
            "kind": body["kind"],
            "path": key,
            "file_name": body["file_name"],
            "content_type": content_type,
            "size_bytes": body["size_bytes"],
            "expires_on": body.get("expires_on"),
            "uploaded_by": ctx.actor_id,
        }
    )
    upload = await st.storage.signed_upload(
        st.settings.storage_bucket_documents, key, content_type, DOC_MAX_BYTES
    )
    return {
        "document": document_payload(doc),
        "upload_url": upload.url,
        "method": upload.method,
        "headers": upload.headers,
        "expires_at": upload.expires_at,
        "max_bytes": DOC_MAX_BYTES,
    }


async def confirm_document(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, doc_id: uuid.UUID
) -> dict[str, Any]:
    """Checks the stored file really is what it claims (type by its first bytes, size), records
    its SHA-256 and makes it the current document of its kind. Malware scanning is not
    connected yet: documents say `not_scanned`, and reviewers see that (D99)."""
    repo = ListingRepository(uow.session, ctx)
    doc = await repo.document(doc_id, for_update=True)
    if doc is None:
        raise AppError("NOT_FOUND")
    if doc.state != "awaiting_upload":
        return document_payload(doc)
    try:
        data = await st.storage.get(st.settings.storage_bucket_documents, doc.path)
    except Exception as exc:
        raise AppError("INVALID_TRANSITION", "The file has not been uploaded yet.") from exc
    problem = None
    if not data:
        problem = "The file is empty."
    elif len(data) > DOC_MAX_BYTES:
        problem = "The file is larger than 10 MB."
    elif not any(data.startswith(m) for m in MAGIC[doc.content_type]) or (
        doc.content_type == "image/webp" and data[8:12] != b"WEBP"
    ):
        problem = "The file is not the type it claims to be."
    if problem:
        doc = await repo.update_document(
            doc.id, {"state": "refused", "refused_reason": problem, "size_bytes": None}
        )
        await write_audit(
            uow.session,
            ctx,
            "listing.document_refused",
            "property_document",
            doc.id,
            new_value={"reason": problem},
        )
        raise _field_error("file", problem)
    doc = await repo.update_document(
        doc.id, {"state": "uploaded", "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}
    )
    await repo.replace_current(doc.kind, doc.id)
    await write_audit(
        uow.session,
        ctx,
        "listing.document_upload",
        "property_document",
        doc.id,
        new_value={"kind": doc.kind, "file_name": doc.file_name, "size_bytes": doc.size_bytes},
    )
    return document_payload(doc)


async def list_documents(uow: UnitOfWork, ctx: TenantContext, *, history: bool) -> list[dict[str, Any]]:
    docs = await ListingRepository(uow.session, ctx).documents(current_only=not history)
    return [document_payload(d) for d in docs if history or d.state == "uploaded"]


async def document_url(st: AppState, uow: UnitOfWork, ctx: TenantContext, doc_id: uuid.UUID) -> str:
    doc = await ListingRepository(uow.session, ctx).document(doc_id)
    if doc is None or doc.state != "uploaded":
        raise AppError("NOT_FOUND")
    await write_audit(uow.session, ctx, "listing.document_view", "property_document", doc.id)
    return await st.storage.signed_download(st.settings.storage_bucket_documents, doc.path)


# --- Photos --------------------------------------------------------------------------------


async def _check_room_type(uow: UnitOfWork, ctx: TenantContext, room_type_id: uuid.UUID | None) -> None:
    if room_type_id is None:
        return
    found = (
        await uow.session.execute(
            select(RoomType.id).where(
                RoomType.hotel_id == ctx.hotel_id, RoomType.id == room_type_id, RoomType.deleted_at.is_(None)
            )
        )
    ).first()
    if found is None:
        raise _field_error("room_type_id", "Choose one of your room types.")


async def start_image(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, body: dict[str, Any]
) -> dict[str, Any]:
    content_type = body["content_type"]
    if content_type not in IMAGE_TYPES or body["size_bytes"] > IMAGE_MAX_BYTES:
        raise _field_error("content_type", "Upload a JPEG or WebP photo of 10 MB or less.")
    repo = ListingRepository(uow.session, ctx)
    if await repo.image_count() >= MAX_IMAGES:
        raise _field_error("file", f"A listing holds at most {MAX_IMAGES} photos. Remove one first.")
    await _check_room_type(uow, ctx, body.get("room_type_id"))
    key = hotel_key(ctx.hotel_id, "listing", f"{uuid.uuid4()}.{IMAGE_TYPES[content_type]}")
    image = await repo.add_image(
        {
            "path": key,
            "caption": body.get("caption"),
            "area": body.get("area") or "property",
            "room_type_id": body.get("room_type_id"),
            "sort": body.get("sort") or 0,
            "created_by": ctx.actor_id,
        }
    )
    upload = await st.storage.signed_upload(
        st.settings.storage_bucket_assets, key, content_type, IMAGE_MAX_BYTES
    )
    await write_audit(
        uow.session, ctx, "listing.image_add", "property_image", image.id, new_value={"area": image.area}
    )
    return {
        "image": image_payload(image, None),
        "upload_url": upload.url,
        "method": upload.method,
        "headers": upload.headers,
        "expires_at": upload.expires_at,
        "max_bytes": IMAGE_MAX_BYTES,
    }


async def list_images(st: AppState, uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    images = await ListingRepository(uow.session, ctx).images()
    keys = {i.id: (i.variants or {}).get("480") for i in images}
    urls = await st.storage.signed_downloads(
        st.settings.storage_bucket_assets, [k for k in keys.values() if k]
    )
    return [image_payload(i, urls.get(keys[i.id] or "")) for i in images]


async def update_image(
    uow: UnitOfWork, ctx: TenantContext, image_id: uuid.UUID, body: dict[str, Any]
) -> dict[str, Any]:
    repo = ListingRepository(uow.session, ctx)
    if await repo.image(image_id) is None:
        raise AppError("NOT_FOUND")
    if "room_type_id" in body:
        await _check_room_type(uow, ctx, body["room_type_id"])
    values: dict[str, Any] = {k: body[k] for k in ("caption", "area", "sort", "room_type_id") if k in body}
    updated = await repo.update_image(image_id, values)
    if updated is None:  # pragma: no cover - the row is locked above
        raise AppError("PRECONDITION_FAILED")
    await refresh_projection(uow, ctx)
    return image_payload(updated, None)


async def delete_image(st: AppState, uow: UnitOfWork, ctx: TenantContext, image_id: uuid.UUID) -> None:
    repo = ListingRepository(uow.session, ctx)
    image = await repo.image(image_id)
    if image is None:
        raise AppError("NOT_FOUND")
    await repo.delete_image(image_id)
    await write_audit(
        uow.session, ctx, "listing.image_delete", "property_image", image_id, old_value={"path": image.path}
    )
    await refresh_projection(uow, ctx)


# --- Verification case (hotel side) --------------------------------------------------------


async def submit(st: AppState, uow: UnitOfWork, ctx: TenantContext) -> dict[str, Any]:
    """Send the property for verification, or send it back after Diyneco asked for more."""
    repo = ListingRepository(uow.session, ctx)
    hotel = await _hotel(uow, ctx)
    if hotel.status == "closed":
        raise AppError("INVALID_TRANSITION", "A closed property cannot be verified.")
    market = (
        await uow.session.execute(select(Market.marketplace_status).where(Market.country == hotel.country))
    ).scalar_one_or_none()
    if market not in ("listing", "live"):
        raise AppError(
            "INVALID_TRANSITION",
            "Diyneco is not verifying properties in this country yet.",
            details={"country": hotel.country},
        )
    missing = [i for i in await _readiness(uow, ctx, hotel) if not i["done"]]
    if missing:
        raise AppError(
            "VALIDATION_FAILED",
            "Some details are still missing.",
            details={
                "fields": [{"field": i["code"], "problem": i["text"], "type": "missing"} for i in missing]
            },
        )
    case = await repo.open_case(for_update=True)
    if case is None:
        case = await repo.create_case()
    if case.status not in ("draft", "more_info_required"):
        raise AppError(
            "INVALID_TRANSITION",
            "This property's verification is already with Diyneco.",
            details={"status": case.status},
        )
    before = case.status
    case = await repo.update_case(
        case.id, {"status": "submitted", "submitted_at": datetime.now(UTC), "info_requested": None}
    )
    await repo.add_event(
        case.id,
        {
            "actor_id": ctx.actor_id,
            "actor_kind": "hotel",
            "action": "resubmitted" if before == "more_info_required" else "submitted",
            "from_status": before,
            "to_status": "submitted",
        },
    )
    await write_audit(
        uow.session,
        ctx,
        "verification.submit",
        "verification_case",
        case.id,
        old_value={"status": before},
        new_value={"status": "submitted"},
    )
    await emit(
        uow.session,
        ctx,
        "VERIFICATION_SUBMITTED",
        ["platform"],
        {"hotel_id": str(ctx.hotel_id), "case_id": str(case.id)},
    )
    return case_payload(case, await repo.checks(case.id)) or {}


# --- Public projection ---------------------------------------------------------------------


def _search_text(hotel: Hotel, lp: ListingProfile) -> str:
    a = hotel.address or {}
    parts = [hotel.name, a.get("city"), a.get("suburb"), a.get("region"), a.get("line2"), lp.headline or ""]
    return " ".join(p for p in parts if p).lower()


async def refresh_projection(uow: UnitOfWork, ctx: TenantContext) -> bool:
    return await refresh_listing(uow.session, ctx)


async def refresh_listing(s: AsyncSession, ctx: TenantContext) -> bool:
    """Rebuilds (or removes) this hotel's public listing row. Returns whether it is live.

    Live only when: the hotel is active, its verification case is approved, the hotel has
    switched publishing on, moderation has not suspended it, and at least one room type is
    listed. Paid promotion can never change this (it is not an input)."""
    repo = ListingRepository(s, ctx)
    hotel = await HotelRepository(s, ctx).get()
    lp = await repo.listing()
    case = await repo.open_case()
    room_types = list(
        (
            await s.execute(
                select(RoomType)
                .where(
                    RoomType.hotel_id == ctx.hotel_id,
                    RoomType.deleted_at.is_(None),
                    RoomType.listed.is_(True),
                )
                .order_by(RoomType.base_rate_minor)
            )
        ).scalars()
    )
    market = (
        (
            await s.execute(select(Market.marketplace_status).where(Market.country == hotel.country))
        ).scalar_one_or_none()
        if hotel is not None
        else None
    )
    live = bool(
        market in ("listing", "live")
        and hotel is not None
        and hotel.status == "active"
        and lp is not None
        and lp.published
        and lp.moderation_status == "clear"
        and lp.description
        and case is not None
        and case.status == "approved"
        and room_types
    )
    if not live or hotel is None or lp is None or case is None:
        await s.execute(delete(ListingProperty).where(ListingProperty.property_id == ctx.hotel_id))
        return False
    checks = {c.code: c.status for c in await repo.checks(case.id)}
    business = await repo.business()
    images = [
        i for i in await repo.images() if i.variants and "error" not in i.variants and "480" in i.variants
    ]
    a = hotel.address or {}
    settings = (
        await s.execute(select(HotelSettings).where(HotelSettings.hotel_id == ctx.hotel_id))
    ).scalar_one()
    values: dict[str, Any] = {
        "slug": hotel.slug,
        "name": hotel.name,
        # ECTA s43: who the traveller contracts with (the business, never the representative).
        "legal_name": business.registered_name if business else hotel.legal_name,
        "registration_number": business.registration_number if business else None,
        "phone": hotel.phone,
        "email": hotel.email,
        "property_type": hotel.property_type,
        "country": hotel.country,
        "region": a.get("region"),
        "city": a.get("city"),
        "suburb": a.get("suburb") or a.get("line2"),
        "address_line": a.get("line1"),
        "latitude": lp.latitude,
        "longitude": lp.longitude,
        "headline": lp.headline,
        "description": lp.description,
        "amenities": list(lp.amenities),
        "currency": settings.currency,
        "from_price_minor": min(rt.base_rate_minor for rt in room_types),
        "check_in_from": lp.check_in_from,
        "check_out_until": lp.check_out_until,
        "house_rules": lp.house_rules,
        "children_allowed": lp.children_allowed,
        "pets_allowed": lp.pets_allowed,
        "smoking_allowed": lp.smoking_allowed,
        "images": [
            {
                "id": str(i.id),
                "caption": i.caption,
                "area": i.area,
                "room_type_id": str(i.room_type_id) if i.room_type_id else None,
                "widths": {w: k for w, k in (i.variants or {}).items() if w.isdigit()},
            }
            for i in images
        ],
        "room_types": [
            {
                "id": str(rt.id),
                "name": rt.name,
                "description": rt.description,
                "base_rate_minor": rt.base_rate_minor,
                "capacity": rt.capacity,
                "max_adults": rt.max_adults or rt.capacity,
                "max_children": rt.max_children,
                "beds": list(rt.beds),
                "size_m2": rt.size_m2,
                "amenities": list(rt.amenities),
            }
            for rt in room_types
        ],
        "verified_at": case.decided_at or datetime.now(UTC),
        "inspected": checks.get("physical_inspection") == "passed",
        "search_text": _search_text(hotel, lp),
        "updated_at": datetime.now(UTC),
    }
    stmt = pg_insert(ListingProperty).values(property_id=ctx.hotel_id, **values)
    await s.execute(stmt.on_conflict_do_update(index_elements=[ListingProperty.property_id], set_=values))
    return True


async def expire_due_session(s: AsyncSession, ctx: TenantContext, today: date) -> bool:
    """Worker: an approved case past its re-verification date, or whose required document has
    expired, becomes `expired` and the listing comes down until the hotel is verified again."""
    repo = ListingRepository(s, ctx)
    case = await repo.open_case(for_update=True)
    if case is None or case.status != "approved":
        return False
    hotel = await HotelRepository(s, ctx).get()
    if hotel is None:
        return False
    reason = None
    if case.reverify_on is not None and case.reverify_on <= today:
        reason = "Re-verification is due."
    else:
        required = {r.kind for r in await repo.requirements(hotel.country, hotel.property_type) if r.required}
        for d in await repo.documents():
            if d.kind in required and d.expires_on is not None and d.expires_on <= today:
                reason = "A required document has expired."
                break
    if reason is None:
        return False
    await repo.update_case(case.id, {"status": "expired", "decision_reason": reason})
    await repo.add_event(
        case.id,
        {
            "actor_kind": "system",
            "action": "expired",
            "from_status": "approved",
            "to_status": "expired",
            "note": reason,
        },
    )
    await write_audit(
        s, ctx, "verification.expire", "verification_case", case.id, new_value={"reason": reason}
    )
    await refresh_listing(s, ctx)
    return True


async def owner_emails(uow: UnitOfWork, hotel_id: uuid.UUID) -> list[str]:
    return [str(e) for e in (await uow.session.execute(OWNER_EMAILS_SQL, {"h": hotel_id})).scalars()]


async def expire_verifications(sessionmaker: Any) -> int:
    """Worker, once per job pass: expire approved cases that are due (see expire_due)."""
    async with sessionmaker() as s, s.begin():
        hotels = [
            r[0]
            for r in (
                await s.execute(
                    sql("SELECT hotel_id FROM app.admin_verification_queue() WHERE status = 'approved'")
                )
            ).all()
        ]
    expired = 0
    today = datetime.now(UTC).date()
    for hotel_id in hotels:
        ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="worker")
        async with sessionmaker() as s, s.begin():
            await set_tenant(s, hotel_id)
            if await expire_due_session(s, ctx, today):
                expired += 1
    return expired
