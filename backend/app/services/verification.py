"""The verification desk: Diyneco staff review properties for the marketplace (D99).

Platform requests carry no hotel. The queue comes from one narrow definer function; every look
at or change to one property runs under that hotel's own context (admin._enter), so RLS still
applies and the hotel's audit log shows what Diyneco did and who did it (D48).

A case moves:  draft -> submitted -> under_review -> approved | rejected | more_info_required
               more_info_required -> submitted (the hotel answers)
               approved -> suspended | under_review (reopened) | expired (worker)
               suspended -> under_review (reopened)
Approval needs every check passed or not applicable (a physical inspection may be not
applicable: the public "inspected" mark shows only when one really passed) and every required
document accepted and in date.
"""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select, text

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork
from app.models.domain import RoomType
from app.models.listings import VerificationCase
from app.models.tenancy import Hotel, User
from app.realtime.outbox import emit, hotel_channel
from app.repositories.listings import ListingRepository
from app.services import listings
from app.services.admin import _enter

REVERIFY_AFTER = timedelta(days=365)
CHECK_LABELS = {
    "business_identity": "Business identity",
    "property_existence": "The property exists",
    "operating_authority": "Authority to operate",
    "address": "Address",
    "contact": "Contact details",
    "legal_documents": "Legal documents",
    "bank_account": "Bank account for payouts",
    "listing_content": "Listing content",
    "physical_inspection": "Physical inspection",
}
MAY_BE_NOT_APPLICABLE = {"physical_inspection", "operating_authority"}


async def queue(uow: UnitOfWork, status: str | None) -> list[dict[str, Any]]:
    rows = (await uow.session.execute(text("SELECT * FROM app.admin_verification_queue()"))).mappings().all()
    out = [dict(r) for r in rows if status is None or r["status"] == status]
    order = {"submitted": 0, "under_review": 1, "more_info_required": 2, "suspended": 3}
    out.sort(key=lambda r: (order.get(r["status"], 9), r["submitted_at"] or r["updated_at"]))
    return out


def score(checks: list[dict[str, Any]]) -> int:
    """Internal only: share of applicable checks passed, 0 to 100. Never shown publicly."""
    applicable = [c for c in checks if c["status"] != "not_applicable"]
    if not applicable:
        return 0
    passed = sum(1 for c in applicable if c["status"] == "passed")
    return round(100 * passed / len(applicable))


async def _case(
    uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, *, for_update: bool = False
) -> VerificationCase:
    case = await ListingRepository(uow.session, ctx).case(case_id, for_update=for_update)
    if case is None:
        raise AppError("NOT_FOUND")
    return case


async def _names(uow: UnitOfWork, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = await uow.session.execute(select(User.id, User.name).where(User.id.in_(ids)))
    return {r[0]: r[1] for r in rows}


async def detail(st: AppState, uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID) -> dict[str, Any]:
    hotel = await _enter(uow, ctx)
    repo = ListingRepository(uow.session, ctx)
    case = await _case(uow, ctx, case_id)
    checks = await repo.checks(case.id)
    events = await repo.events(case.id)
    docs = await repo.documents(current_only=False)
    names = await _names(
        uow,
        {
            x
            for x in [
                case.decided_by,
                case.assigned_to,
                *(c.checked_by for c in checks),
                *(e.actor_id for e in events),
                *(d.reviewed_by for d in docs),
            ]
            if x
        },
    )
    check_rows = [
        {
            "code": c.code,
            "label": CHECK_LABELS[c.code],
            "status": c.status,
            "note": c.note,
            "checked_by": names.get(c.checked_by) if c.checked_by else None,
            "checked_at": c.checked_at,
        }
        for c in checks
    ]
    room_types = (
        (
            await uow.session.execute(
                select(RoomType).where(RoomType.hotel_id == ctx.hotel_id, RoomType.deleted_at.is_(None))
            )
        )
        .scalars()
        .all()
    )
    images = await listings.list_images(st, uow, ctx)
    return {
        "case": {
            "id": case.id,
            "status": case.status,
            "submitted_at": case.submitted_at,
            "decided_at": case.decided_at,
            "decided_by": names.get(case.decided_by) if case.decided_by else None,
            "decision_reason": case.decision_reason,
            "info_requested": case.info_requested,
            "assigned_to": names.get(case.assigned_to) if case.assigned_to else None,
            "reverify_on": case.reverify_on,
            "version": case.version,
        },
        "score": score(check_rows),
        "checks": check_rows,
        "hotel": _hotel_facts(hotel),
        "business": listings.business_payload(await repo.business()),
        "listing": listings.listing_payload(await repo.listing()),
        "requirements": await listings._requirement_rows(uow, ctx, hotel),
        "documents": [
            {
                **listings.document_payload(d),
                "current": d.replaced_by is None,
                "reviewed_by": names.get(d.reviewed_by) if d.reviewed_by else None,
            }
            for d in docs
        ],
        "room_types": [
            {
                "id": rt.id,
                "name": rt.name,
                "description": rt.description,
                "capacity": rt.capacity,
                "max_adults": rt.max_adults,
                "max_children": rt.max_children,
                "listed": rt.listed,
            }
            for rt in room_types
        ],
        "images": images,
        "events": [
            {
                "action": e.action,
                "actor": names.get(e.actor_id)
                if e.actor_id
                else ("System" if e.actor_kind == "system" else None),
                "actor_kind": e.actor_kind,
                "from_status": e.from_status,
                "to_status": e.to_status,
                "note": e.note,
                "at": e.created_at,
            }
            for e in events
        ],
    }


def _hotel_facts(h: Hotel) -> dict[str, Any]:
    return {
        "id": h.id,
        "name": h.name,
        "code": h.code,
        "status": h.status,
        "country": h.country,
        "property_type": h.property_type,
        "room_count": h.room_count,
        "address": h.address or {},
        "phone": h.phone,
        "email": h.email,
        "website": h.website,
    }


async def document_url(st: AppState, uow: UnitOfWork, ctx: TenantContext, doc_id: uuid.UUID) -> str:
    await _enter(uow, ctx)
    doc = await ListingRepository(uow.session, ctx).document(doc_id)
    if doc is None or doc.state != "uploaded":
        raise AppError("NOT_FOUND")
    await write_audit(uow.session, ctx, "verification.document_view", "property_document", doc.id)
    return await st.storage.signed_download(st.settings.storage_bucket_documents, doc.path)


async def reveal_id_number(st: AppState, uow: UnitOfWork, ctx: TenantContext) -> str | None:
    """The representative's ID number, decrypted for a reviewer (step-up, audited)."""
    await _enter(uow, ctx)
    b = await ListingRepository(uow.session, ctx).business()
    if b is None or b.rep_id_number_enc is None:
        return None
    await write_audit(uow.session, ctx, "verification.id_number_view", "business_profile", ctx.hotel_id)
    plain = await st.keyring.decrypt(
        str(ctx.hotel_id), b.rep_id_number_enc, listings.id_number_context(ctx.hotel_id)
    )
    return plain.decode()


async def _move(
    uow: UnitOfWork,
    ctx: TenantContext,
    case: VerificationCase,
    action: str,
    to_status: str,
    values: dict[str, Any] | None = None,
    note: str | None = None,
) -> VerificationCase:
    repo = ListingRepository(uow.session, ctx)
    updated = await repo.update_case(case.id, {"status": to_status, **(values or {})})
    await repo.add_event(
        case.id,
        {
            "actor_id": ctx.actor_id,
            "actor_kind": "platform",
            "action": action,
            "from_status": case.status,
            "to_status": to_status,
            "note": note,
        },
    )
    await write_audit(
        uow.session,
        ctx,
        f"verification.{action}",
        "verification_case",
        case.id,
        old_value={"status": case.status},
        new_value={"status": to_status},
        reason=note,
    )
    payload = {"hotel_id": str(ctx.hotel_id), "case_id": str(case.id), "status": to_status}
    await emit(
        uow.session, ctx, "VERIFICATION_UPDATED", ["platform", hotel_channel(ctx.hotel_id, "ops")], payload
    )
    await listings.refresh_projection(uow, ctx)
    return updated


def _need(case: VerificationCase, allowed: set[str], action: str) -> None:
    if case.status not in allowed:
        raise AppError(
            "INVALID_TRANSITION",
            f"A case that is {case.status.replace('_', ' ')} cannot be {action}.",
            details={"status": case.status},
        )


async def _notify(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, hotel: Hotel, subject: str, body: str, template: str
) -> None:
    for email in await listings.owner_emails(uow, ctx.hotel_id):
        await st.mailer.queue(
            uow, hotel_id=ctx.hotel_id, template=template, to=email, subject=subject, body=body
        )


async def start_review(uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID) -> dict[str, Any]:
    await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"submitted"}, "taken for review")
    await _move(uow, ctx, case, "review_started", "under_review", {"assigned_to": ctx.actor_id})
    return {"status": "under_review"}


async def set_check(
    uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, code: str, status: str, note: str | None
) -> dict[str, Any]:
    await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"under_review"}, "checked")
    if status == "not_applicable" and code not in MAY_BE_NOT_APPLICABLE:
        raise AppError("VALIDATION_FAILED", f"{CHECK_LABELS[code]} always applies.")
    if status == "failed" and not (note or "").strip():
        raise AppError("REASON_REQUIRED", "Say why the check failed.")
    repo = ListingRepository(uow.session, ctx)
    before = next((c for c in await repo.checks(case.id) if c.code == code), None)
    if before is None:
        raise AppError("NOT_FOUND")
    pending = status == "pending"
    updated = await repo.set_check(
        case.id,
        code,
        {
            "status": status,
            "note": (note or "").strip() or None,
            "checked_by": None if pending else ctx.actor_id,
            "checked_at": None if pending else datetime.now(UTC),
        },
    )
    if updated is None:  # pragma: no cover - the row is locked above
        raise AppError("PRECONDITION_FAILED")
    await repo.add_event(
        case.id,
        {
            "actor_id": ctx.actor_id,
            "actor_kind": "platform",
            "action": f"check_{status}",
            "note": f"{CHECK_LABELS[code]}" + (f": {note.strip()}" if note and note.strip() else ""),
        },
    )
    await write_audit(
        uow.session,
        ctx,
        "verification.check",
        "verification_case",
        case.id,
        old_value={code: before.status},
        new_value={code: status},
        reason=note,
    )
    return {"code": code, "status": status}


async def review_document(
    uow: UnitOfWork,
    ctx: TenantContext,
    doc_id: uuid.UUID,
    decision: str,
    note: str | None,
    expires_on: date | None,
) -> dict[str, Any]:
    await _enter(uow, ctx)
    repo = ListingRepository(uow.session, ctx)
    doc = await repo.document(doc_id, for_update=True)
    if doc is None or doc.state != "uploaded":
        raise AppError("NOT_FOUND")
    if decision == "rejected" and not (note or "").strip():
        raise AppError("REASON_REQUIRED", "Say what is wrong with the document, so the property can fix it.")
    values: dict[str, Any] = {
        "review_status": decision,
        "review_note": (note or "").strip() or None,
        "reviewed_by": ctx.actor_id,
        "reviewed_at": datetime.now(UTC),
    }
    if expires_on is not None:
        values["expires_on"] = expires_on
    updated = await repo.update_document(doc.id, values)
    await write_audit(
        uow.session,
        ctx,
        "verification.document_review",
        "property_document",
        doc.id,
        old_value={"review_status": doc.review_status},
        new_value={"review_status": decision},
        reason=note,
    )
    return listings.document_payload(updated)


async def request_info(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, message: str
) -> dict[str, Any]:
    hotel = await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"submitted", "under_review"}, "sent back for more information")
    await _move(uow, ctx, case, "info_requested", "more_info_required", {"info_requested": message}, message)
    await _notify(
        st,
        uow,
        ctx,
        hotel,
        f"{hotel.name}: Diyneco needs more information",
        f"To finish verifying {hotel.name}, Diyneco needs the following:\n\n{message}\n\n"
        "Open Listing in the Diyneco app, update your details or documents and send them back.",
        "verification_info_requested",
    )
    return {"status": "more_info_required"}


async def approve(
    st: AppState,
    uow: UnitOfWork,
    ctx: TenantContext,
    case_id: uuid.UUID,
    note: str | None,
    reverify_on: date | None,
) -> dict[str, Any]:
    hotel = await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"under_review"}, "approved")
    repo = ListingRepository(uow.session, ctx)
    problems = [
        CHECK_LABELS[c.code]
        for c in await repo.checks(case.id)
        if c.status not in ("passed", "not_applicable")
    ]
    today = datetime.now(UTC).date()
    requirements = await listings._requirement_rows(uow, ctx, hotel)
    for r in requirements:
        d = r["document"]
        if not r["required"]:
            continue
        if d is None or d["review_status"] != "accepted":
            problems.append(f"Document not accepted: {r['label']}")
        elif d["expires_on"] is not None and d["expires_on"] <= today:
            problems.append(f"Document expired: {r['label']}")
    if problems:
        raise AppError(
            "INVALID_TRANSITION",
            "Every check must pass and every required document be accepted first.",
            details={"missing": problems},
        )
    due = reverify_on or (today + REVERIFY_AFTER)
    if due <= today:
        raise AppError("VALIDATION_FAILED", "Re-verification must be in the future.")
    await _move(
        uow,
        ctx,
        case,
        "approved",
        "approved",
        {
            "decided_by": ctx.actor_id,
            "decided_at": datetime.now(UTC),
            "decision_reason": note,
            "reverify_on": due,
        },
        note,
    )
    await _notify(
        st,
        uow,
        ctx,
        hotel,
        f"{hotel.name} is verified on Diyneco",
        f"{hotel.name} has passed Diyneco's verification. Open Listing in the Diyneco app and switch on "
        "Publish to appear in the marketplace.",
        "verification_approved",
    )
    return {"status": "approved", "reverify_on": due}


async def reject(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, reason: str
) -> dict[str, Any]:
    hotel = await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"submitted", "under_review"}, "rejected")
    await _move(
        uow,
        ctx,
        case,
        "rejected",
        "rejected",
        {"decided_by": ctx.actor_id, "decided_at": datetime.now(UTC), "decision_reason": reason},
        reason,
    )
    await _notify(
        st,
        uow,
        ctx,
        hotel,
        f"{hotel.name} was not verified",
        f"Diyneco could not verify {hotel.name}:\n\n{reason}\n\n"
        "You can fix this and apply again from Listing.",
        "verification_rejected",
    )
    return {"status": "rejected"}


async def suspend(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, reason: str
) -> dict[str, Any]:
    """Withdraws the verified status (fraud report, closure, suspicious listing...)."""
    hotel = await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"approved"}, "suspended")
    await _move(uow, ctx, case, "suspended", "suspended", {"decision_reason": reason}, reason)
    await _notify(
        st,
        uow,
        ctx,
        hotel,
        f"{hotel.name}: verification suspended",
        f"Diyneco has suspended the verification of {hotel.name}, so it no longer appears in the "
        f"marketplace:\n\n{reason}\n\nReply to this email or contact Diyneco support to resolve it.",
        "verification_suspended",
    )
    return {"status": "suspended"}


async def reopen(uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, reason: str) -> dict[str, Any]:
    await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"approved", "suspended"}, "reopened")
    await _move(
        uow,
        ctx,
        case,
        "reopened",
        "under_review",
        {"assigned_to": ctx.actor_id, "decided_at": None, "decided_by": None},
        reason,
    )
    return {"status": "under_review"}


async def schedule_reverification(
    uow: UnitOfWork, ctx: TenantContext, case_id: uuid.UUID, on: date
) -> dict[str, Any]:
    await _enter(uow, ctx)
    case = await _case(uow, ctx, case_id, for_update=True)
    _need(case, {"approved"}, "rescheduled")
    if on <= datetime.now(UTC).date():
        raise AppError("VALIDATION_FAILED", "Re-verification must be in the future.")
    repo = ListingRepository(uow.session, ctx)
    await repo.update_case(case.id, {"reverify_on": on})
    await repo.add_event(
        case.id,
        {"actor_id": ctx.actor_id, "actor_kind": "platform", "action": "reverify_scheduled", "note": str(on)},
    )
    await write_audit(
        uow.session,
        ctx,
        "verification.reverify_scheduled",
        "verification_case",
        case.id,
        old_value={"reverify_on": str(case.reverify_on)},
        new_value={"reverify_on": str(on)},
    )
    return {"status": case.status, "reverify_on": on}


async def moderate_listing(
    st: AppState, uow: UnitOfWork, ctx: TenantContext, action: str, reason: str | None
) -> dict[str, Any]:
    """Content moderation: hide or restore the public listing without touching verification."""
    hotel = await _enter(uow, ctx)
    repo = ListingRepository(uow.session, ctx)
    lp = await repo.ensure_listing()
    target = "suspended" if action == "suspend" else "clear"
    if lp.moderation_status == target:
        return listings.listing_payload(lp)
    if action == "suspend" and not (reason or "").strip():
        raise AppError("REASON_REQUIRED", "Give a reason for hiding the listing.")
    updated = await repo.update_listing(
        None, {"moderation_status": target, "moderation_reason": reason if action == "suspend" else None}
    )
    if updated is None:  # pragma: no cover - the row is locked above
        raise AppError("PRECONDITION_FAILED")
    await write_audit(
        uow.session,
        ctx,
        f"listing.moderation_{action}",
        "listing_profile",
        ctx.hotel_id,
        old_value={"moderation_status": lp.moderation_status},
        new_value={"moderation_status": target},
        reason=reason,
    )
    await listings.refresh_projection(uow, ctx)
    if action == "suspend":
        await _notify(
            st,
            uow,
            ctx,
            hotel,
            f"{hotel.name}: listing hidden",
            f"Diyneco has hidden the marketplace listing of {hotel.name}:\n\n{reason}\n\n"
            "Update the listing in the Diyneco app and contact support to have it restored.",
            "listing_suspended",
        )
    return listings.listing_payload(updated)
