"""Traveller accounts (E3, D106): sign-up with an emailed code, sign-in, rotating sessions,
password reset, profile, deletion and favourites.

Travellers are kept apart from staff and Diyneco accounts (their own table, token kind and
sessions), so nothing a traveller holds can open a hotel or admin endpoint (D75's rule,
extended). Every answer that could reveal whether an address has an account is the same
either way (anti-enumeration), wrong codes are counted in their own transaction, and five wrong
passwords lock sign-in for 15 minutes.
"""

from __future__ import annotations

import hmac
import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import crypto
from app.core.errors import AppError
from app.core.passwords import check_password
from app.core.state import AppState
from app.db.session import UnitOfWork
from app.integrations import supabase_auth
from app.models.customers import Customer, CustomerCode, CustomerFavourite, CustomerSession
from app.models.listings import ListingProperty
from app.models.traveller_push import CustomerNotification, CustomerPushDevice

ACCESS_TTL_S = 15 * 60
REFRESH_TTL = timedelta(days=60)
CODE_TTL = timedelta(minutes=15)
CODE_RESEND_AFTER = timedelta(seconds=60)
CODE_ATTEMPTS = 5
LOCK_AFTER = 5
LOCK_FOR = timedelta(minutes=15)
MAX_SESSIONS = 10


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Client:
    ip: str | None
    user_agent: str | None


def payload(c: Customer) -> dict[str, Any]:
    return {
        "id": c.id,
        "email": c.email,
        "name": c.name,
        "phone": c.phone,
        "country": c.country,
        "email_verified": c.email_verified_at is not None,
        "marketing_opt_in": c.marketing_opt_in,
        "notify_reminders": c.notify_reminders,
        "notify_review_requests": c.notify_review_requests,
        "notify_push": c.notify_push,
        "language": c.language,
        "profile_complete": c.auth_user_id is None or c.profile_completed_at is not None,
        "created_at": c.created_at,
    }


def _code_hash(st: AppState, customer_id: uuid.UUID, purpose: str, code: str) -> bytes:
    return crypto.sha256(f"customer:{purpose}:{customer_id}:{code}:{st.settings.pairing_code_pepper}")


def _wrong_code() -> AppError:
    return AppError(
        "VALIDATION_FAILED",
        "That code is not right or has expired. Use the code in the newest email, or ask for a new one.",
        details={"fields": [{"field": "code", "problem": "Invalid or expired.", "type": "token"}]},
    )


async def _by_email(s: AsyncSession, email: str) -> Customer | None:
    return (
        await s.execute(select(Customer).where(Customer.email == email.strip(), Customer.status == "active"))
    ).scalar_one_or_none()


async def _send_code(st: AppState, uow: UnitOfWork, c: Customer, purpose: str) -> None:
    """Only the newest code works; at most one a minute."""
    s = uow.session
    last = (
        await s.execute(
            select(func.max(CustomerCode.created_at)).where(
                CustomerCode.customer_id == c.id, CustomerCode.purpose == purpose
            )
        )
    ).scalar_one()
    if last is not None and last > _now() - CODE_RESEND_AFTER:
        return
    await s.execute(
        update(CustomerCode)
        .where(
            CustomerCode.customer_id == c.id, CustomerCode.purpose == purpose, CustomerCode.used_at.is_(None)
        )
        .values(used_at=_now())
    )
    code = f"{secrets.randbelow(1_000_000):06d}"
    await s.execute(
        insert(CustomerCode).values(
            customer_id=c.id,
            purpose=purpose,
            code_hash=_code_hash(st, c.id, purpose, code),
            expires_at=_now() + CODE_TTL,
        )
    )
    if purpose == "verify_email":
        subject = f"{code} is your Diyneco code"
        body = (
            f"Welcome to Diyneco, {c.name}.\n\nYour code is {code}\n\nEnter it within 15 minutes to confirm "
            "your email. Never share it: Diyneco will never ask you for it.\n\n"
            "If you did not create a Diyneco account, ignore this email."
        )
    else:
        subject = f"{code} is your Diyneco password reset code"
        body = (
            f"Your code is {code}\n\nEnter it within 15 minutes to choose a new password. If you did not "
            "ask to reset your password, ignore this email: your password has not changed."
        )
    await st.mailer.queue(
        uow, hotel_id=None, template=f"customer_{purpose}", to=c.email, subject=subject, body=body
    )


async def _spend_code(st: AppState, uow: UnitOfWork, c: Customer | None, purpose: str, code: str) -> None:
    if c is None:
        raise _wrong_code()
    s = uow.session
    row = (
        await s.execute(
            select(CustomerCode)
            .where(
                CustomerCode.customer_id == c.id,
                CustomerCode.purpose == purpose,
                CustomerCode.used_at.is_(None),
                CustomerCode.expires_at > _now(),
            )
            .order_by(CustomerCode.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        raise _wrong_code()
    if not hmac.compare_digest(row.code_hash, _code_hash(st, c.id, purpose, code)):
        async with st.db.sessionmaker() as s2, s2.begin():  # counted although this request fails
            await s2.execute(
                update(CustomerCode)
                .where(CustomerCode.id == row.id, CustomerCode.used_at.is_(None))
                .values(attempts=CustomerCode.attempts + 1)
            )
            await s2.execute(
                update(CustomerCode)
                .where(CustomerCode.id == row.id, CustomerCode.attempts >= CODE_ATTEMPTS)
                .values(used_at=_now())
            )
        raise _wrong_code()
    spent = await s.execute(
        update(CustomerCode)
        .where(CustomerCode.id == row.id, CustomerCode.used_at.is_(None))
        .values(used_at=_now())
    )
    if spent.rowcount != 1:  # type: ignore[attr-defined]
        raise _wrong_code()


# --- Sign-up and sign-in -------------------------------------------------------------------


async def register(st: AppState, uow: UnitOfWork, body: dict[str, Any]) -> None:
    """Always answers the same. A new address gets an account and a code; an unconfirmed one
    gets a new code; a confirmed one gets an email saying someone tried to sign up."""
    s = uow.session
    email = str(body["email"]).strip().lower()
    check_password(body["password"], email=email)
    existing = (await s.execute(select(Customer).where(Customer.email == email))).scalar_one_or_none()
    if existing is not None:
        if existing.status != "active":
            return
        if existing.email_verified_at is None:
            await _send_code(st, uow, existing, "verify_email")
        else:
            await st.mailer.queue(
                uow,
                hotel_id=None,
                template="customer_signup_existing",
                to=existing.email,
                subject="Someone tried to create a Diyneco account with your email",
                body=(
                    "You already have a Diyneco account. If this was you, sign in instead, or reset your "
                    "password if you have forgotten it. If it was not you, you can ignore this email."
                ),
            )
        return
    opt_in = bool(body.get("marketing_opt_in"))
    consent_text = (body.get("marketing_consent_text") or "").strip() or None
    if opt_in and not consent_text:
        raise AppError("VALIDATION_FAILED", "Send the consent wording the traveller agreed to.")
    c = (
        await s.execute(
            insert(Customer)
            .values(
                email=email,
                name=body["name"].strip(),
                phone=body.get("phone"),
                country=body.get("country"),
                password_hash=await crypto.hash_secret_async(body["password"]),
                marketing_opt_in=opt_in,
                marketing_consent_text=consent_text if opt_in else None,
                marketing_consent_at=_now() if opt_in else None,
            )
            .returning(Customer)
        )
    ).scalar_one()
    await _send_code(st, uow, c, "verify_email")


async def resend(st: AppState, uow: UnitOfWork, email: str) -> None:
    c = await _by_email(uow.session, email)
    if c is not None and c.email_verified_at is None:
        await _send_code(st, uow, c, "verify_email")


@dataclass(frozen=True)
class Tokens:
    access_token: str
    expires_in: int
    refresh_token: str
    customer: Customer


async def _issue(
    st: AppState, s: AsyncSession, c: Customer, client: Client, family_id: uuid.UUID | None = None
) -> Tokens:
    if family_id is None:
        family_id = uuid.uuid4()
        live = (
            (
                await s.execute(
                    select(CustomerSession.id)
                    .where(CustomerSession.customer_id == c.id, CustomerSession.revoked_at.is_(None))
                    .order_by(CustomerSession.created_at)
                )
            )
            .scalars()
            .all()
        )
        if len(live) >= MAX_SESSIONS:
            await s.execute(
                update(CustomerSession)
                .where(CustomerSession.id.in_(live[: len(live) - MAX_SESSIONS + 1]))
                .values(revoked_at=_now(), revoked_reason="session_limit")
            )
    refresh = crypto.random_token("crt_")
    sid = (
        await s.execute(
            insert(CustomerSession)
            .values(
                customer_id=c.id,
                family_id=family_id,
                refresh_hash=crypto.sha256(refresh),
                user_agent=(client.user_agent or "")[:300] or None,
                ip=client.ip,
                expires_at=_now() + REFRESH_TTL,
            )
            .returning(CustomerSession.id)
        )
    ).scalar_one()
    access, _ = st.jwt.sign("access", {"sub": str(c.id), "kind": "customer", "sid": str(sid)}, ACCESS_TTL_S)
    return Tokens(access, ACCESS_TTL_S, refresh, c)


async def verify(st: AppState, uow: UnitOfWork, email: str, code: str, client: Client) -> Tokens:
    """Confirms the address and signs the traveller in."""
    c = await _by_email(uow.session, email)
    await _spend_code(st, uow, c, "verify_email", code)
    assert c is not None  # noqa: S101 - _spend_code refuses None
    if c.email_verified_at is None:
        c.email_verified_at = _now()
    return await _issue(st, uow.session, c, client)


async def sign_in_with_supabase(
    st: AppState, uow: UnitOfWork, access_token: str, client: Client, *, end_other_sessions: bool = False
) -> Tokens:
    """Opens a Diyneco session for the person Supabase Auth says this is (D122). The first time,
    the account with the same confirmed address is taken over, or a new one is made."""
    s = uow.session
    who = await supabase_auth.user_of(st.settings, access_token)
    c = (
        await s.execute(select(Customer).where(Customer.auth_user_id == who.id).with_for_update())
    ).scalar_one_or_none()
    if c is None:
        await s.execute(
            pg_insert(Customer)
            .values(email=who.email, name=who.suggested_name or who.email.split("@")[0][:120])
            .on_conflict_do_nothing(index_elements=[Customer.email])
        )
        c = (
            await s.execute(select(Customer).where(Customer.email == who.email).with_for_update())
        ).scalar_one()
        if c.email_verified_at is None:
            # Whoever typed this address before never proved it was theirs: nothing of theirs stays.
            c.password_hash = None
            end_other_sessions = True
        # A sign-in that Supabase deleted and the same person made again replaces the old one.
        c.auth_user_id = who.id
        c.email_verified_at = c.email_verified_at or _now()
    if c.status != "active":
        raise AppError("UNAUTHENTICATED")
    if c.email != who.email:
        taken = select(Customer.id).where(Customer.email == who.email, Customer.id != c.id)
        if (await s.execute(taken)).first() is None:
            c.email = who.email
    if end_other_sessions:
        await _end_sessions(s, c.id, "password_reset")
    await s.flush()
    return await _issue(st, s, c, client)


async def _end_sessions(s: AsyncSession, customer_id: uuid.UUID, reason: str) -> None:
    await s.execute(
        update(CustomerSession)
        .where(CustomerSession.customer_id == customer_id, CustomerSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
    )


def _bad_login() -> AppError:
    return AppError("UNAUTHENTICATED", "The email or password is not right.")


async def login(st: AppState, uow: UnitOfWork, email: str, password: str, client: Client) -> Tokens:
    s = uow.session
    c = await _by_email(s, email)
    if c is None:
        await crypto.verify_secret_async(None, password)  # same time whether or not the account exists
        raise _bad_login()
    if c.locked_until is not None and c.locked_until > _now():
        raise AppError(
            "RATE_LIMITED", "Too many attempts. Try again in a few minutes or reset your password."
        )
    if not await crypto.verify_secret_async(c.password_hash, password):
        async with st.db.sessionmaker() as s2, s2.begin():
            fails = (
                await s2.execute(
                    update(Customer)
                    .where(Customer.id == c.id)
                    .values(failed_logins=Customer.failed_logins + 1)
                    .returning(Customer.failed_logins)
                )
            ).scalar_one()
            if fails >= LOCK_AFTER:
                await s2.execute(
                    update(Customer)
                    .where(Customer.id == c.id)
                    .values(failed_logins=0, locked_until=_now() + LOCK_FOR)
                )
        raise _bad_login()
    if c.email_verified_at is None:
        await _send_code(st, uow, c, "verify_email")
        raise AppError(
            "UNAUTHENTICATED",
            "Confirm your email first: we have sent you a code.",
            details={"reason": "email_unverified"},
        )
    c.failed_logins = 0
    c.locked_until = None
    return await _issue(st, s, c, client)


async def refresh(st: AppState, uow: UnitOfWork, token: str, client: Client) -> Tokens:
    """Rotates the refresh token; a token used twice ends its whole family (replay)."""
    s = uow.session
    row = (
        await s.execute(
            select(CustomerSession)
            .where(CustomerSession.refresh_hash == crypto.sha256(token))
            .with_for_update()
        )
    ).scalar_one_or_none()
    if row is None or row.expires_at <= _now():
        raise AppError("UNAUTHENTICATED")
    if row.revoked_at is not None:
        async with st.db.sessionmaker() as s2, s2.begin():
            await s2.execute(
                update(CustomerSession)
                .where(CustomerSession.family_id == row.family_id, CustomerSession.revoked_at.is_(None))
                .values(revoked_at=_now(), revoked_reason="refresh_reuse")
            )
        raise AppError("UNAUTHENTICATED")
    c = (await s.execute(select(Customer).where(Customer.id == row.customer_id))).scalar_one()
    if c.status != "active":
        raise AppError("UNAUTHENTICATED")
    row.revoked_at = _now()
    row.revoked_reason = "rotated"
    return await _issue(st, s, c, client, row.family_id)


async def logout(uow: UnitOfWork, session_id: uuid.UUID) -> None:
    await uow.session.execute(
        update(CustomerSession)
        .where(CustomerSession.id == session_id, CustomerSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason="logout")
    )


async def forgot(st: AppState, uow: UnitOfWork, email: str) -> None:
    c = await _by_email(uow.session, email)
    if c is not None:
        await _send_code(st, uow, c, "reset_password")


async def reset(st: AppState, uow: UnitOfWork, email: str, code: str, password: str) -> None:
    c = await _by_email(uow.session, email)
    await _spend_code(st, uow, c, "reset_password", code)
    assert c is not None  # noqa: S101
    check_password(password, email=c.email)
    c.password_hash = await crypto.hash_secret_async(password)
    c.email_verified_at = c.email_verified_at or _now()  # the code proved the address
    c.failed_logins = 0
    c.locked_until = None
    await _end_sessions(uow.session, c.id, "password_reset")


# --- Profile -------------------------------------------------------------------------------


async def get(uow: UnitOfWork, customer_id: uuid.UUID) -> Customer:
    c = (await uow.session.execute(select(Customer).where(Customer.id == customer_id))).scalar_one_or_none()
    if c is None or c.status != "active":
        raise AppError("UNAUTHENTICATED")
    return c


async def update_profile(uow: UnitOfWork, customer_id: uuid.UUID, body: dict[str, Any]) -> dict[str, Any]:
    c = await get(uow, customer_id)
    for key in ("notify_reminders", "notify_review_requests", "notify_push", "language"):
        if body.get(key) is not None:
            setattr(c, key, body[key])
    for key in ("name", "phone", "country"):
        if key in body and (body[key] is not None or key != "name"):
            setattr(c, key, body[key])
    if "marketing_opt_in" in body and body["marketing_opt_in"] is not None:
        if body["marketing_opt_in"]:
            text_ = (body.get("marketing_consent_text") or "").strip()
            if not text_:
                raise AppError("VALIDATION_FAILED", "Send the consent wording the traveller agreed to.")
            c.marketing_opt_in, c.marketing_consent_text, c.marketing_consent_at = True, text_, _now()
        else:
            c.marketing_opt_in, c.marketing_consent_text, c.marketing_consent_at = False, None, None
    await uow.session.flush()
    return payload(c)


async def complete_profile(uow: UnitOfWork, customer_id: uuid.UUID, body: dict[str, Any]) -> dict[str, Any]:
    await update_profile(uow, customer_id, body)
    c = await get(uow, customer_id)
    c.profile_completed_at = c.profile_completed_at or _now()
    await uow.session.flush()
    return payload(c)


async def delete_account(st: AppState, uow: UnitOfWork, customer_id: uuid.UUID) -> None:
    """POPIA deletion: the account's personal details go; bookings keep only what the property
    must keep by law (they hold their own copy of the guest's details, under its retention)."""
    c = await get(uow, customer_id)
    c.email = f"deleted+{c.id}@invalid.diyneco"
    c.name = "Deleted traveller"
    c.phone = None
    c.country = None
    c.password_hash = None
    c.marketing_opt_in, c.marketing_consent_text, c.marketing_consent_at = False, None, None
    c.status = "deleted"
    c.deleted_at = _now()
    c.language = None
    s = uow.session
    await _end_sessions(s, c.id, "account_deleted")
    await s.execute(delete(CustomerNotification).where(CustomerNotification.customer_id == c.id))
    await s.execute(delete(CustomerPushDevice).where(CustomerPushDevice.customer_id == c.id))
    if c.auth_user_id is not None and st.settings.traveller_supabase:
        # Last: if Supabase does not answer, nothing here is deleted either and they can try again.
        await s.flush()
        await supabase_auth.delete_user(st.settings, c.auth_user_id)
    c.auth_user_id = None
    await s.execute(delete(CustomerFavourite).where(CustomerFavourite.customer_id == c.id))


async def favourites(uow: UnitOfWork, customer_id: uuid.UUID) -> list[uuid.UUID]:
    return list(
        (
            await uow.session.execute(
                select(CustomerFavourite.property_id)
                .where(CustomerFavourite.customer_id == customer_id)
                .order_by(CustomerFavourite.created_at.desc())
            )
        ).scalars()
    )


async def set_favourite(uow: UnitOfWork, customer_id: uuid.UUID, property_id: uuid.UUID, on: bool) -> None:
    s = uow.session
    if on:
        listed = (
            await s.execute(
                select(ListingProperty.property_id).where(ListingProperty.property_id == property_id)
            )
        ).first()
        if listed is None:
            raise AppError("NOT_FOUND")
        await s.execute(
            pg_insert(CustomerFavourite)
            .values(customer_id=customer_id, property_id=property_id)
            .on_conflict_do_nothing()
        )
    else:
        await s.execute(
            delete(CustomerFavourite).where(
                CustomerFavourite.customer_id == customer_id, CustomerFavourite.property_id == property_id
            )
        )
