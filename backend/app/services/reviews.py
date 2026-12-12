"""Verified-stay reviews (E7, D109).

Only the traveller who made a marketplace booking may review it, once, after the stay was
checked out and within 90 days. The property may answer publicly and report a review; only
Diyneco staff can hide one, with a reason, and every hide or restore is audited. The public
listing carries the average and the count of published reviews.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.audit.writer import write_audit
from app.core.errors import AppError
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.care import SCORES, Review, ReviewReport
from app.models.domain import Stay
from app.models.listings import ListingProperty
from app.models.rates import Booking
from app.services.admin import _enter

REVIEW_WINDOW = timedelta(days=90)
PAGE = 20


def _public(r: Review) -> dict[str, Any]:
    return {
        "id": r.id,
        "reviewer_name": r.reviewer_name,
        "stayed_on": r.stayed_on.strftime("%Y-%m"),
        "overall": r.overall,
        "scores": {k: getattr(r, k) for k in SCORES if getattr(r, k) is not None},
        "title": r.title,
        "body": r.body,
        "response": r.response,
        "response_at": r.response_at,
        "created_at": r.created_at,
    }


def _short_name(full: str) -> str:
    parts = full.strip().split()
    if not parts:
        return "Guest"
    return parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."


async def refresh_rating(s: AsyncSession, hotel_id: uuid.UUID) -> None:
    avg, n = (
        await s.execute(
            select(func.avg(Review.overall), func.count()).where(
                Review.hotel_id == hotel_id, Review.status == "published"
            )
        )
    ).one()
    await s.execute(
        update(ListingProperty)
        .where(ListingProperty.property_id == hotel_id)
        .values(rating_x10=round(float(avg) * 10) if avg is not None else None, review_count=int(n))
    )


async def write(
    uow: UnitOfWork, customer_id: uuid.UUID, customer_name: str, reference: str, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    row = (
        await s.execute(
            text("SELECT hotel_id, booking_id FROM app.customer_booking_by_reference(:c, :r)"),
            {"c": customer_id, "r": reference},
        )
    ).first()
    if row is None:
        raise AppError("NOT_FOUND")
    hotel_id, booking_id = row
    await set_tenant(s, hotel_id)
    try:
        b = (
            await s.execute(select(Booking).where(Booking.hotel_id == hotel_id, Booking.id == booking_id))
        ).scalar_one()
        stay = (
            await s.execute(select(Stay).where(Stay.hotel_id == hotel_id, Stay.id == b.stay_id))
        ).scalar_one()
        if stay.status != "checked_out" or stay.checked_out_at is None:
            raise AppError("INVALID_TRANSITION", "You can review a stay once you have checked out.")
        if datetime.now(UTC) - stay.checked_out_at > REVIEW_WINDOW:
            raise AppError("INVALID_TRANSITION", "Reviews can be written up to 90 days after the stay.")
        exists = (await s.execute(select(Review.id).where(Review.booking_id == booking_id))).first()
        if exists:
            raise AppError("INVALID_TRANSITION", "You have already reviewed this stay.")
        r = (
            await s.execute(
                insert(Review)
                .values(
                    hotel_id=hotel_id,
                    booking_id=booking_id,
                    customer_id=customer_id,
                    reviewer_name=_short_name(customer_name),
                    stayed_on=b.arrival_date,
                    overall=body["overall"],
                    title=(body.get("title") or "").strip() or None,
                    body=(body.get("body") or "").strip() or None,
                    **{k: body.get(k) for k in SCORES},
                )
                .returning(Review)
            )
        ).scalar_one()
        await refresh_rating(s, hotel_id)
        return _public(r)
    finally:
        await set_tenant(s, None)


async def for_property(uow: UnitOfWork, slug: str, page: int) -> dict[str, Any]:
    s = uow.session
    p = (await s.execute(select(ListingProperty).where(ListingProperty.slug == slug))).scalar_one_or_none()
    if p is None:
        raise AppError("NOT_FOUND")
    await set_tenant(s, p.property_id)
    try:
        q = select(Review).where(Review.hotel_id == p.property_id, Review.status == "published")
        rows = (
            (await s.execute(q.order_by(Review.created_at.desc()).offset((page - 1) * PAGE).limit(PAGE)))
            .scalars()
            .all()
        )
        averages = (
            await s.execute(
                select(*[func.avg(getattr(Review, k)) for k in SCORES]).where(
                    Review.hotel_id == p.property_id, Review.status == "published"
                )
            )
        ).one()
        return {
            "rating": p.rating_x10 / 10 if p.rating_x10 else None,
            "count": p.review_count,
            "scores": {k: round(float(v), 1) for k, v in zip(SCORES, averages, strict=True) if v is not None},
            "data": [_public(r) for r in rows],
            "page": page,
        }
    finally:
        await set_tenant(s, None)


async def report_public(
    uow: UnitOfWork, slug: str, review_id: uuid.UUID, reason: str, note: str | None, kind: str
) -> None:
    s = uow.session
    p = (
        await s.execute(select(ListingProperty.property_id).where(ListingProperty.slug == slug))
    ).scalar_one_or_none()
    if p is None:
        raise AppError("NOT_FOUND")
    await set_tenant(s, p)
    try:
        if (
            await s.execute(select(Review.id).where(Review.hotel_id == p, Review.id == review_id))
        ).first() is None:
            raise AppError("NOT_FOUND")
        await s.execute(
            insert(ReviewReport).values(
                hotel_id=p, review_id=review_id, reporter_kind=kind, reason=reason, note=note
            )
        )
    finally:
        await set_tenant(s, None)


# --- The property's side -------------------------------------------------------------------


async def list_for_hotel(uow: UnitOfWork, ctx: TenantContext) -> list[dict[str, Any]]:
    rows = (
        await uow.session.execute(
            select(Review)
            .where(Review.hotel_id == ctx.hotel_id)
            .order_by(Review.created_at.desc())
            .limit(200)
        )
    ).scalars()
    return [{**_public(r), "status": r.status, "hidden_reason": r.hidden_reason} for r in rows]


async def respond(uow: UnitOfWork, ctx: TenantContext, review_id: uuid.UUID, text_: str) -> dict[str, Any]:
    r = (
        await uow.session.execute(
            update(Review)
            .where(Review.hotel_id == ctx.hotel_id, Review.id == review_id)
            .values(response=text_.strip(), response_at=datetime.now(UTC), response_by=ctx.actor_id)
            .returning(Review)
        )
    ).scalar_one_or_none()
    if r is None:
        raise AppError("NOT_FOUND")
    await write_audit(uow.session, ctx, "review.respond", "review", r.id, new_value={"length": len(text_)})
    return _public(r)


async def report_by_hotel(
    uow: UnitOfWork, ctx: TenantContext, review_id: uuid.UUID, reason: str, note: str | None
) -> None:
    s = uow.session
    if (
        await s.execute(select(Review.id).where(Review.hotel_id == ctx.hotel_id, Review.id == review_id))
    ).first() is None:
        raise AppError("NOT_FOUND")
    await s.execute(
        insert(ReviewReport).values(
            hotel_id=ctx.hotel_id, review_id=review_id, reporter_kind="property", reason=reason, note=note
        )
    )
    await write_audit(s, ctx, "review.report", "review", review_id, new_value={"reason": reason})


# --- Moderation (Diyneco staff) --------------------------------------------------------------


async def open_reports(uow: UnitOfWork) -> list[dict[str, Any]]:
    rows = (await uow.session.execute(text("SELECT * FROM app.admin_open_review_reports()"))).mappings().all()
    out = []
    for r in rows:
        await set_tenant(uow.session, r["hotel_id"])
        review = (await uow.session.execute(select(Review).where(Review.id == r["review_id"]))).scalar_one()
        await set_tenant(uow.session, None)
        out.append({**dict(r), "review": {**_public(review), "status": review.status}})
    return out


async def moderate(
    uow: UnitOfWork, ctx: TenantContext, review_id: uuid.UUID, action: str, reason: str | None
) -> dict[str, Any]:
    await _enter(uow, ctx)
    s = uow.session
    if action == "hide" and not (reason or "").strip():
        raise AppError("REASON_REQUIRED", "Give the reason for hiding the review.")
    r = (
        await s.execute(
            update(Review)
            .where(Review.hotel_id == ctx.hotel_id, Review.id == review_id)
            .values(
                status="hidden" if action == "hide" else "published",
                hidden_reason=reason if action == "hide" else None,
            )
            .returning(Review)
        )
    ).scalar_one_or_none()
    if r is None:
        raise AppError("NOT_FOUND")
    await s.execute(
        update(ReviewReport)
        .where(
            ReviewReport.hotel_id == ctx.hotel_id,
            ReviewReport.review_id == review_id,
            ReviewReport.resolved_at.is_(None),
        )
        .values(
            resolved_at=datetime.now(UTC),
            resolved_by=ctx.actor_id,
            outcome="hidden" if action == "hide" else "kept",
        )
    )
    await write_audit(
        s, ctx, f"review.{action}", "review", review_id, new_value={"status": r.status}, reason=reason
    )
    await refresh_rating(s, ctx.hotel_id)
    return {**_public(r), "status": r.status, "hidden_reason": r.hidden_reason}
