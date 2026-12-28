"""Support tickets (E7, D109): complaints, booking and payment disputes, refund requests,
verification questions and general help, from travellers and properties, handled by Diyneco
staff with assignment, priority, status and an append-only thread (internal notes stay
internal). Each reply emails the other side."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, insert, select, update

from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import UnitOfWork
from app.models.care import PlatformFeedback, SupportMessage, SupportTicket
from app.models.customers import Customer
from app.models.tenancy import User
from app.services.traveller_push.inbox import notify

OPEN = ("open", "waiting_on_requester", "waiting_on_property")


def _ticket(
    t: SupportTicket, messages: list[SupportMessage] | None = None, *, staff: bool = False
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "id": t.id,
        "number": t.number,
        "requester_kind": t.requester_kind,
        "category": t.category,
        "subject": t.subject,
        "booking_reference": t.booking_reference,
        "status": t.status,
        "priority": t.priority,
        "created_at": t.created_at,
        "updated_at": t.updated_at,
        "resolved_at": t.resolved_at,
    }
    if staff:
        out["customer_id"] = t.customer_id
        out["property_id"] = t.property_id
        out["assigned_to"] = t.assigned_to
    if messages is not None:
        out["messages"] = [
            {
                "author_kind": m.author_kind,
                "author_name": m.author_name,
                "body": m.body,
                "internal": m.internal,
                "at": m.created_at,
            }
            for m in messages
            if staff or not m.internal
        ]
    return out


async def _messages(uow: UnitOfWork, ticket_id: uuid.UUID) -> list[SupportMessage]:
    return list(
        (
            await uow.session.execute(
                select(SupportMessage)
                .where(SupportMessage.ticket_id == ticket_id)
                .order_by(SupportMessage.created_at)
            )
        ).scalars()
    )


async def open_ticket(
    st: AppState,
    uow: UnitOfWork,
    body: dict[str, Any],
    *,
    kind: str,
    author_name: str,
    customer_id: uuid.UUID | None = None,
    property_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    reply_to: str | None = None,
) -> dict[str, Any]:
    s = uow.session
    t = (
        await s.execute(
            insert(SupportTicket)
            .values(
                requester_kind=kind,
                customer_id=customer_id,
                property_id=property_id,
                requester_user=user_id,
                category=body["category"],
                subject=body["subject"].strip(),
                booking_reference=(body.get("booking_reference") or "").upper() or None,
                priority="high" if body["category"] in ("payment_dispute", "booking_dispute") else "normal",
            )
            .returning(SupportTicket)
        )
    ).scalar_one()
    await s.execute(
        insert(SupportMessage).values(
            ticket_id=t.id,
            author_kind=kind,
            author_id=customer_id or user_id,
            author_name=author_name,
            body=body["message"].strip(),
        )
    )
    if reply_to:
        await st.mailer.queue(
            uow,
            hotel_id=None,
            template="support_opened",
            to=reply_to,
            subject=f"{t.number}: we have your message",
            body=(
                f'Thank you. Diyneco support has your request "{t.subject}" ({t.number}) '
                "and will reply by email."
            ),
        )
    return _ticket(t, await _messages(uow, t.id))


async def mine(
    uow: UnitOfWork, *, customer_id: uuid.UUID | None = None, property_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    q = select(SupportTicket)
    q = (
        q.where(SupportTicket.customer_id == customer_id)
        if customer_id
        else q.where(SupportTicket.property_id == property_id)
    )
    return [
        _ticket(t)
        for t in (await uow.session.execute(q.order_by(SupportTicket.updated_at.desc()).limit(100))).scalars()
    ]


async def _own(
    uow: UnitOfWork, ticket_id: uuid.UUID, customer_id: uuid.UUID | None, property_id: uuid.UUID | None
) -> SupportTicket:
    t = (
        await uow.session.execute(select(SupportTicket).where(SupportTicket.id == ticket_id))
    ).scalar_one_or_none()
    if (
        t is None
        or (customer_id and t.customer_id != customer_id)
        or (property_id and t.property_id != property_id)
    ):
        raise AppError("NOT_FOUND")
    return t


async def read(
    uow: UnitOfWork,
    ticket_id: uuid.UUID,
    *,
    customer_id: uuid.UUID | None = None,
    property_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    t = await _own(uow, ticket_id, customer_id, property_id)
    return _ticket(t, await _messages(uow, t.id))


async def reply(
    uow: UnitOfWork,
    ticket_id: uuid.UUID,
    message: str,
    *,
    kind: str,
    author_name: str,
    author_id: uuid.UUID | None,
    customer_id: uuid.UUID | None = None,
    property_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    t = await _own(uow, ticket_id, customer_id, property_id)
    if t.status == "closed":
        raise AppError("INVALID_TRANSITION", "This request is closed. Open a new one if you still need help.")
    await uow.session.execute(
        insert(SupportMessage).values(
            ticket_id=t.id,
            author_kind=kind,
            author_id=author_id,
            author_name=author_name,
            body=message.strip(),
        )
    )
    t = (
        await uow.session.execute(
            update(SupportTicket)
            .where(SupportTicket.id == t.id)
            .values(status="open", resolved_at=None)
            .returning(SupportTicket)
        )
    ).scalar_one()
    return _ticket(t, await _messages(uow, t.id))


# --- Diyneco staff -------------------------------------------------------------------------


async def queue(uow: UnitOfWork, status: str | None) -> list[dict[str, Any]]:
    q = select(SupportTicket)
    q = q.where(SupportTicket.status == status) if status else q.where(SupportTicket.status.in_(OPEN))
    order = {"urgent": 0, "high": 1, "normal": 2, "low": 3}
    rows = list((await uow.session.execute(q.order_by(SupportTicket.created_at).limit(300))).scalars())
    rows.sort(key=lambda t: (order.get(t.priority, 9), t.created_at))
    return [_ticket(t, staff=True) for t in rows]


async def staff_read(uow: UnitOfWork, ticket_id: uuid.UUID) -> dict[str, Any]:
    t = (
        await uow.session.execute(select(SupportTicket).where(SupportTicket.id == ticket_id))
    ).scalar_one_or_none()
    if t is None:
        raise AppError("NOT_FOUND")
    return _ticket(t, await _messages(uow, t.id), staff=True)


async def staff_reply(
    st: AppState, uow: UnitOfWork, ticket_id: uuid.UUID, actor: dict[str, Any], message: str, internal: bool
) -> dict[str, Any]:
    s = uow.session
    t = (await s.execute(select(SupportTicket).where(SupportTicket.id == ticket_id))).scalar_one_or_none()
    if t is None:
        raise AppError("NOT_FOUND")
    message_id = (
        await s.execute(
            insert(SupportMessage)
            .values(
                ticket_id=t.id,
                author_kind="staff",
                author_id=actor["actor_id"],
                author_name="Diyneco support",
                body=message.strip(),
                internal=internal,
            )
            .returning(SupportMessage.id)
        )
    ).scalar_one()
    if not internal:
        t = (
            await s.execute(
                update(SupportTicket)
                .where(SupportTicket.id == t.id)
                .values(status="waiting_on_requester")
                .returning(SupportTicket)
            )
        ).scalar_one()
        to = None
        if t.customer_id:
            await notify(s, t.customer_id, "support_reply", key=f"support:{message_id}", link="/account")
            to = (
                await s.execute(select(Customer.email).where(Customer.id == t.customer_id))
            ).scalar_one_or_none()
        elif t.requester_user:
            to = (await s.execute(select(User.email).where(User.id == t.requester_user))).scalar_one_or_none()
        if to:
            await st.mailer.queue(
                uow,
                hotel_id=None,
                template="support_reply",
                to=str(to),
                subject=f"{t.number}: reply from Diyneco support",
                body=f"{message.strip()}\n\nReply in your Diyneco account to continue ({t.number}).",
            )
    return _ticket(t, await _messages(uow, t.id), staff=True)


async def staff_update(uow: UnitOfWork, ticket_id: uuid.UUID, body: dict[str, Any]) -> dict[str, Any]:
    values: dict[str, Any] = {k: body[k] for k in ("status", "priority", "assigned_to") if k in body}
    if values.get("status") in ("resolved", "closed"):
        values["resolved_at"] = datetime.now(UTC)
    t = (
        await uow.session.execute(
            update(SupportTicket)
            .where(SupportTicket.id == ticket_id)
            .values(**values)
            .returning(SupportTicket)
        )
    ).scalar_one_or_none()
    if t is None:
        raise AppError("NOT_FOUND")
    return _ticket(t, await _messages(uow, t.id), staff=True)


# --- Feedback about Diyneco itself -----------------------------------------------------------


async def give_feedback(uow: UnitOfWork, body: dict[str, Any], **who: Any) -> None:
    await uow.session.execute(
        insert(PlatformFeedback).values(
            rating=body["rating"],
            topic=body.get("topic") or "general",
            comment=(body.get("comment") or "").strip() or None,
            page=body.get("page"),
            **who,
        )
    )


async def feedback_summary(uow: UnitOfWork, days: int) -> dict[str, Any]:
    since = datetime.now(UTC) - timedelta(days=days)
    s = uow.session
    rows = (
        (
            await s.execute(
                select(PlatformFeedback)
                .where(PlatformFeedback.created_at >= since)
                .order_by(PlatformFeedback.created_at.desc())
                .limit(200)
            )
        )
        .scalars()
        .all()
    )
    by = (
        await s.execute(
            select(PlatformFeedback.source, func.avg(PlatformFeedback.rating), func.count())
            .where(PlatformFeedback.created_at >= since)
            .group_by(PlatformFeedback.source)
        )
    ).all()
    return {
        "days": days,
        "by_source": [{"source": r[0], "average": round(float(r[1]), 2), "count": int(r[2])} for r in by],
        "latest": [
            {
                "source": f.source,
                "rating": f.rating,
                "topic": f.topic,
                "comment": f.comment,
                "page": f.page,
                "at": f.created_at,
            }
            for f in rows
        ],
    }
