"""Markets: opening Diyneco's marketplace country by country (D102).

Diyneco knows every country (app/core/countries.py). Three independent gates decide what
happens in one:
- hotel signups: operational_countries (D84), unchanged;
- marketplace status (this module): closed -> listing (properties can be verified and prepare
  listings) -> live (travellers can find and book);
- the launch checklist: going live needs every legal and operational item confirmed by a named
  person, and the country's verification document list confirmed (no drafts).

Moving back (live -> listing, listing -> closed) is always allowed, with a reason: a market can
be paused at once if a legal problem appears. Every change is audited at platform level.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import delete, insert, select, update

from app.audit.writer import write_platform_audit
from app.core.countries import COUNTRIES
from app.core.errors import AppError
from app.db.session import UnitOfWork
from app.models.listings import Market, MarketCheck, VerificationRequirement
from app.models.rates import CountryChargeRow
from app.models.tenancy import User

CHECK_ITEMS: dict[str, str] = {
    "data_protection": "Data protection registration or licence in place in this country "
    "(e.g. Information Officer registered in South Africa; POTRAZ licence and DPO in Zimbabwe)",
    "data_location": "Lawful basis for where this country's personal data is stored and processed",
    "legal_documents": "Terms, privacy notice and guest terms reviewed and published for this country",
    "consumer_law": "Cancellation, refund and price-display rules checked against local consumer law",
    "tax_rules": "Accommodation taxes and tourism levies understood and configured",
    "payment_route": "Lawful payment route decided (pay at the property, or a licensed provider)",
    "legal_review": "Local legal review signed off",
}
STATUSES = ("closed", "listing", "live")
ORDER = {s: i for i, s in enumerate(STATUSES)}


def _not_found() -> AppError:
    return AppError("NOT_FOUND", "Diyneco does not know this country.")


async def status_of(uow: UnitOfWork, country: str) -> str:
    found = (
        await uow.session.execute(select(Market.marketplace_status).where(Market.country == country))
    ).scalar_one_or_none()
    return found or "closed"


async def _requirements(uow: UnitOfWork, country: str) -> list[VerificationRequirement]:
    return list(
        (
            await uow.session.execute(
                select(VerificationRequirement)
                .where(VerificationRequirement.country == country)
                .order_by(VerificationRequirement.sort, VerificationRequirement.kind)
            )
        ).scalars()
    )


def _requirement_payload(r: VerificationRequirement) -> dict[str, Any]:
    return {
        "id": r.id,
        "property_type": r.property_type,
        "kind": r.kind,
        "required": r.required,
        "label": r.label,
        "help": r.help,
        "sort": r.sort,
        "draft": r.draft,
    }


async def detail(uow: UnitOfWork, country: str) -> dict[str, Any]:
    c = COUNTRIES.get(country)
    if c is None:
        raise _not_found()
    s = uow.session
    market = (await s.execute(select(Market).where(Market.country == country))).scalar_one_or_none()
    checks = {
        m.item: m
        for m in (await s.execute(select(MarketCheck).where(MarketCheck.country == country))).scalars()
    }
    names = {
        u.id: u.name
        for u in (
            await s.execute(
                select(User).where(User.id.in_([m.checked_by for m in checks.values() if m.checked_by]))
            )
        ).scalars()
    }
    reqs = await _requirements(uow, country)
    items = []
    for item, label in CHECK_ITEMS.items():
        m = checks.get(item)
        by = m.checked_by if m else None
        items.append(
            {
                "item": item,
                "label": label,
                "done": bool(m and m.done),
                "note": m.note if m else None,
                "checked_by": names.get(by) if by else None,
                "checked_at": m.checked_at if m else None,
            }
        )
    requirements_confirmed = bool(reqs) and not any(r.draft for r in reqs) and any(r.required for r in reqs)
    blockers = [i["label"] for i in items if not i["done"]]
    if not requirements_confirmed:
        blockers.append("Verification document list confirmed (no drafts, at least one required document)")
    return {
        "country": country,
        "name": c.name,
        "currency": c.currency,
        "data_region": c.region,
        "marketplace_status": market.marketplace_status if market else "closed",
        "status_changed_at": market.status_changed_at if market else None,
        "notes": market.notes if market else None,
        "checklist": items,
        "requirements": [_requirement_payload(r) for r in reqs],
        "requirements_confirmed": requirements_confirmed,
        "live_blockers": blockers,
        "version": market.version if market else 0,
    }


async def overview(uow: UnitOfWork) -> list[dict[str, Any]]:
    """Every market that is not closed, plus counts of its checklist."""
    s = uow.session
    markets = list((await s.execute(select(Market).order_by(Market.country))).scalars())
    done: dict[str, int] = {}
    for m in (await s.execute(select(MarketCheck).where(MarketCheck.done.is_(True)))).scalars():
        done[m.country] = done.get(m.country, 0) + 1
    return [
        {
            "country": m.country,
            "name": COUNTRIES[m.country].name if m.country in COUNTRIES else m.country,
            "marketplace_status": m.marketplace_status,
            "checks_done": done.get(m.country, 0),
            "checks_total": len(CHECK_ITEMS),
            "status_changed_at": m.status_changed_at,
        }
        for m in markets
    ]


async def _ensure(uow: UnitOfWork, country: str) -> Market:
    if country not in COUNTRIES:
        raise _not_found()
    s = uow.session
    market = (
        await s.execute(select(Market).where(Market.country == country).with_for_update())
    ).scalar_one_or_none()
    if market is None:
        market = (await s.execute(insert(Market).values(country=country).returning(Market))).scalar_one()
        await s.execute(insert(MarketCheck), [{"country": country, "item": i} for i in CHECK_ITEMS])
    return market


async def set_status(
    uow: UnitOfWork, actor: dict[str, Any], country: str, status: str, reason: str
) -> dict[str, Any]:
    market = await _ensure(uow, country)
    before = market.marketplace_status
    if status == before:
        return await detail(uow, country)
    if status == "live":
        current = await detail(uow, country)
        if current["live_blockers"]:
            raise AppError(
                "INVALID_TRANSITION",
                "Every launch check must be confirmed before travellers can book in this country.",
                details={"missing": current["live_blockers"]},
            )
    if status == "listing" and ORDER[before] < ORDER["listing"] and not await _requirements(uow, country):
        raise AppError(
            "INVALID_TRANSITION",
            "Add this country's verification documents before properties can be verified here.",
        )
    await uow.session.execute(
        update(Market)
        .where(Market.country == country)
        .values(
            marketplace_status=status,
            status_changed_at=datetime.now(UTC),
            status_changed_by=actor["actor_id"],
            version=Market.version + 1,
        )
    )
    await write_platform_audit(
        uow.session,
        **actor,
        action="platform.market_status",
        entity_type="market",
        entity_id=None,
        new_value={"country": country, "from": before, "to": status, "reason": reason},
    )
    return await detail(uow, country)


async def set_check(
    uow: UnitOfWork, actor: dict[str, Any], country: str, item: str, done: bool, note: str | None
) -> dict[str, Any]:
    await _ensure(uow, country)
    if done and not (note or "").strip():
        raise AppError(
            "REASON_REQUIRED", "Say how this was confirmed (a reference, a document or who advised)."
        )
    await uow.session.execute(
        update(MarketCheck)
        .where(MarketCheck.country == country, MarketCheck.item == item)
        .values(
            done=done,
            note=(note or "").strip() or None,
            checked_by=actor["actor_id"] if done else None,
            checked_at=datetime.now(UTC) if done else None,
        )
    )
    await write_platform_audit(
        uow.session,
        **actor,
        action="platform.market_check",
        entity_type="market",
        entity_id=None,
        new_value={"country": country, "item": item, "done": done, "note": note},
    )
    # A live market whose check is withdrawn goes back to listing at once.
    if not done and await status_of(uow, country) == "live":
        await set_status(uow, actor, country, "listing", f"Launch check withdrawn: {item}")
    return await detail(uow, country)


async def put_requirement(
    uow: UnitOfWork,
    actor: dict[str, Any],
    country: str,
    body: dict[str, Any],
    requirement_id: uuid.UUID | None,
) -> dict[str, Any]:
    """Adds or edits one document requirement. Any edit makes the list a draft again, so it must
    be confirmed before the market can go live."""
    if country not in COUNTRIES:
        raise _not_found()
    s = uow.session
    values = {
        "property_type": body.get("property_type"),
        "kind": body["kind"],
        "required": body["required"],
        "label": body["label"],
        "help": body.get("help"),
        "sort": body.get("sort") or 0,
        "draft": True,
    }
    clash = (
        await s.execute(
            select(VerificationRequirement.id).where(
                VerificationRequirement.country == country,
                VerificationRequirement.kind == values["kind"],
                (VerificationRequirement.property_type == values["property_type"])
                if values["property_type"]
                else VerificationRequirement.property_type.is_(None),
            )
        )
    ).scalar_one_or_none()
    if clash is not None and clash != requirement_id:
        raise AppError("VALIDATION_FAILED", "This document is already on the list for that property type.")
    if requirement_id is None:
        await s.execute(insert(VerificationRequirement).values(country=country, **values))
    else:
        done = await s.execute(
            update(VerificationRequirement)
            .where(VerificationRequirement.id == requirement_id, VerificationRequirement.country == country)
            .values(**values)
            .returning(VerificationRequirement.id)
        )
        if done.first() is None:
            raise AppError("NOT_FOUND")
    await s.execute(
        update(VerificationRequirement).where(VerificationRequirement.country == country).values(draft=True)
    )
    await write_platform_audit(
        s,
        **actor,
        action="platform.requirement_put",
        entity_type="verification_requirement",
        entity_id=requirement_id,
        new_value={"country": country, **{k: v for k, v in values.items() if k != "draft"}},
    )
    if await status_of(uow, country) == "live":
        await set_status(uow, actor, country, "listing", "Document list changed; confirm it again.")
    return await detail(uow, country)


async def delete_requirement(
    uow: UnitOfWork, actor: dict[str, Any], country: str, requirement_id: uuid.UUID
) -> dict[str, Any]:
    s = uow.session
    gone = await s.execute(
        delete(VerificationRequirement)
        .where(VerificationRequirement.id == requirement_id, VerificationRequirement.country == country)
        .returning(VerificationRequirement.kind)
    )
    kind = gone.scalar_one_or_none()
    if kind is None:
        raise AppError("NOT_FOUND")
    await s.execute(
        update(VerificationRequirement).where(VerificationRequirement.country == country).values(draft=True)
    )
    await write_platform_audit(
        s,
        **actor,
        action="platform.requirement_delete",
        entity_type="verification_requirement",
        entity_id=requirement_id,
        new_value={"country": country, "kind": kind},
    )
    if await status_of(uow, country) == "live":
        await set_status(uow, actor, country, "listing", "Document list changed; confirm it again.")
    return await detail(uow, country)


async def confirm_requirements(uow: UnitOfWork, actor: dict[str, Any], country: str) -> dict[str, Any]:
    reqs = await _requirements(uow, country)
    if not any(r.required for r in reqs):
        raise AppError("INVALID_TRANSITION", "List at least one required document first.")
    await uow.session.execute(
        update(VerificationRequirement).where(VerificationRequirement.country == country).values(draft=False)
    )
    await write_platform_audit(
        uow.session,
        **actor,
        action="platform.requirements_confirmed",
        entity_type="market",
        entity_id=None,
        new_value={"country": country, "count": len(reqs)},
    )
    return await detail(uow, country)


# --- Country charges (D103): levies and accommodation taxes per country ---------------------


def charge_payload(r: CountryChargeRow) -> dict[str, Any]:
    return {
        "id": r.id,
        "code": r.code,
        "name": r.name,
        "kind": r.kind,
        "rate_bp": r.rate_bp,
        "amount": {"amount_minor": r.amount_minor, "currency": r.currency} if r.amount_minor else None,
        "region_code": r.region_code,
        "vat_applies": r.vat_applies,
        "collected_for": r.collected_for,
        "starts_on": r.starts_on,
        "ends_on": r.ends_on,
        "draft": r.draft,
    }


async def list_charges(uow: UnitOfWork, country: str) -> list[dict[str, Any]]:
    if country not in COUNTRIES:
        raise _not_found()
    rows = (
        await uow.session.execute(
            select(CountryChargeRow)
            .where(CountryChargeRow.country == country)
            .order_by(CountryChargeRow.starts_on, CountryChargeRow.code)
        )
    ).scalars()
    return [charge_payload(r) for r in rows]


async def add_charge(
    uow: UnitOfWork, actor: dict[str, Any], country: str, body: dict[str, Any]
) -> dict[str, Any]:
    """New charges start as drafts: the pricing engine applies a charge only once confirmed."""
    c = COUNTRIES.get(country)
    if c is None:
        raise _not_found()
    percent = body["kind"] == "percent"
    if percent and body.get("rate_bp") is None:
        raise AppError("VALIDATION_FAILED", "A percentage charge needs its rate.")
    if not percent and body.get("amount") is None:
        raise AppError("VALIDATION_FAILED", "A fixed charge needs its amount.")
    amount = None if percent else body["amount"]
    if body.get("ends_on") and body["ends_on"] < body["starts_on"]:
        raise AppError("VALIDATION_FAILED", "The end date must not be before the start date.")
    row = (
        await uow.session.execute(
            insert(CountryChargeRow)
            .values(
                country=country,
                region_code=body.get("region_code"),
                code=body["code"],
                name=body["name"],
                kind=body["kind"],
                rate_bp=body.get("rate_bp") if percent else None,
                amount_minor=int(amount["amount_minor"]) if amount else None,
                currency=amount["currency"] if amount else None,
                vat_applies=bool(body.get("vat_applies")),
                collected_for=body.get("collected_for"),
                starts_on=body["starts_on"],
                ends_on=body.get("ends_on"),
                created_by=actor["actor_id"],
            )
            .returning(CountryChargeRow)
        )
    ).scalar_one()
    await write_platform_audit(
        uow.session,
        **actor,
        action="platform.charge_add",
        entity_type="country_charge",
        entity_id=row.id,
        new_value={"country": country, "code": row.code, "kind": row.kind, "rate_bp": row.rate_bp},
    )
    return charge_payload(row)


async def confirm_charge(
    uow: UnitOfWork, actor: dict[str, Any], country: str, charge_id: uuid.UUID
) -> dict[str, Any]:
    row = (
        await uow.session.execute(
            update(CountryChargeRow)
            .where(CountryChargeRow.id == charge_id, CountryChargeRow.country == country)
            .values(draft=False)
            .returning(CountryChargeRow)
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("NOT_FOUND")
    await write_platform_audit(
        uow.session,
        **actor,
        action="platform.charge_confirm",
        entity_type="country_charge",
        entity_id=row.id,
        new_value={"country": country, "code": row.code},
    )
    return charge_payload(row)


async def remove_charge(uow: UnitOfWork, actor: dict[str, Any], country: str, charge_id: uuid.UUID) -> None:
    """Drafts are deleted; a confirmed charge is ended instead (its history explains old prices)."""
    s = uow.session
    row = (
        await s.execute(
            select(CountryChargeRow).where(
                CountryChargeRow.id == charge_id, CountryChargeRow.country == country
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("NOT_FOUND")
    if row.draft:
        await s.execute(delete(CountryChargeRow).where(CountryChargeRow.id == charge_id))
    else:
        today = datetime.now(UTC).date()
        await s.execute(
            update(CountryChargeRow)
            .where(CountryChargeRow.id == charge_id)
            .values(ends_on=max(row.starts_on, today))
        )
    await write_platform_audit(
        s,
        **actor,
        action="platform.charge_remove",
        entity_type="country_charge",
        entity_id=charge_id,
        new_value={"country": country, "code": row.code, "ended": not row.draft},
    )
