"""Online payments (D121): the property connects its own provider account, guests pay their bill
on their phone, staff follow payments and refunds, and Diyneco's admin panel can pause a
provider. Money never passes through Diyneco, and neither do card details: the guest types
those on the provider's page."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import IdemUser, Principal, StepUp, Uow, _limit, require_permission, state_of
from app.api.pagination import DEFAULT_LIMIT, Cursor, Limit, decode_cursor, page
from app.api.v1.marketplace import Me, Public
from app.core.errors import AppError
from app.db.session import TenantContext
from app.models.restaurant import Check
from app.schemas.marketplace import TravellerBooking
from app.schemas.online_payments import (
    AdminOnlinePayments,
    BookingPayOptions,
    ConnectionIn,
    ConnectionUses,
    GuestPaymentOut,
    OnlinePaymentList,
    OnlinePaymentSetup,
    OnlineRefundList,
    OnlineRefundOut,
    PayIn,
    PaymentStatus,
    PayOptions,
    ProviderSwitch,
    RefundDecision,
    RefundIn,
    SimulatedOutcome,
    WebhookReceived,
)
from app.services import guest_phones, marketplace
from app.services.online_payments import collect, connections, lists, notices, refunds
from app.services.restaurant import table_orders

router = APIRouter(prefix="/online-payments", tags=["online payments"])
customer_router = APIRouter(prefix="/customer", tags=["customer payments"])
public_router = APIRouter(prefix="/marketplace", tags=["marketplace"])
admin_router = APIRouter(prefix="/admin/online-payments", tags=["admin"])

Read = Annotated[Principal, Depends(require_permission("payments.read"))]
Connect = Annotated[Principal, Depends(require_permission("integrations.manage"))]
AskRefund = Annotated[Principal, Depends(require_permission("folio.adjust.request"))]
ApproveRefund = Annotated[Principal, Depends(require_permission("folio.adjust.approve"))]
Metrics = Annotated[Principal, Depends(require_permission("platform.metrics"))]
Billing = Annotated[Principal, Depends(require_permission("platform.billing.manage"))]


# --- The property: connecting ---------------------------------------------------------------


@router.get("/setup", response_model=OnlinePaymentSetup)
async def setup(request: Request, uow: Uow, principal: Connect) -> dict[str, Any]:
    """The providers this property can use, what each needs, and the connected account. A secret
    is only ever shown as set or not set."""
    return await connections.overview(state_of(request), uow, principal.tenant(request))


@router.put("/setup", response_model=OnlinePaymentSetup)
async def connect(
    body: ConnectionIn, request: Request, uow: Uow, principal: Connect, _s: StepUp
) -> dict[str, Any]:
    """Checks the keys with the provider and stores them encrypted. An empty secret keeps the
    stored one."""
    return await connections.connect(state_of(request), uow, principal.tenant(request), body.model_dump())


@router.patch("/setup", response_model=OnlinePaymentSetup)
async def change(body: ConnectionUses, request: Request, uow: Uow, principal: Connect) -> dict[str, Any]:
    """Which bills guests may pay online, and with which methods."""
    return await connections.change(state_of(request), uow, principal.tenant(request), body.model_dump())


@router.post("/setup/check", response_model=OnlinePaymentSetup)
async def check(request: Request, uow: Uow, principal: Connect) -> dict[str, Any]:
    return await connections.check(state_of(request), uow, principal.tenant(request))


@router.delete("/setup", response_model=OnlinePaymentSetup)
async def disconnect(request: Request, uow: Uow, principal: Connect, _s: StepUp) -> dict[str, Any]:
    """Erases the keys. Refused while a payment or refund is under way."""
    return await connections.disconnect(state_of(request), uow, principal.tenant(request))


# --- The property: payments and refunds -----------------------------------------------------


@router.get("", response_model=OnlinePaymentList)
async def payments(
    request: Request,
    uow: Uow,
    principal: Read,
    status: Annotated[PaymentStatus | None, Query()] = None,
    purpose: Annotated[Literal["stay", "restaurant"] | None, Query()] = None,
    limit: Limit = DEFAULT_LIMIT,
    cursor: Cursor = None,
) -> dict[str, Any]:
    rows = await lists.payments(
        uow,
        principal.tenant(request),
        status=status,
        purpose=purpose,
        after=decode_cursor(cursor, 1),
        limit=limit,
    )
    data, next_cursor = page(rows, limit, lambda r: [str(r[0].id)])
    return {"data": [p for _, p in data], "next_cursor": next_cursor}


@router.get("/refunds", response_model=OnlineRefundList)
async def refund_list(request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return {"data": await lists.refund_list(uow, principal.tenant(request))}


async def _refund(
    idem: IdemUser, uow: Uow, ctx: TenantContext, refund_id: uuid.UUID, status: int
) -> Response:
    row = (await lists.refund_list(uow, ctx, refund_id=refund_id))[0]
    done: Response = await idem.complete(
        uow, status, OnlineRefundOut.model_validate(row).model_dump(mode="json")
    )
    return done


@router.post("/{payment_id}/refunds", status_code=201, response_model=OnlineRefundOut)
async def ask_refund(
    idem: IdemUser, payment_id: uuid.UUID, body: RefundIn, request: Request, uow: Uow, principal: AskRefund
) -> Response:
    """Asks for a refund; someone else has to approve it before any money moves."""
    ctx = principal.tenant(request)
    r = await refunds.request(uow, ctx, payment_id, body.model_dump())
    return await _refund(idem, uow, ctx, r.id, 201)


@router.post("/refunds/{refund_id}/decision", response_model=OnlineRefundOut)
async def decide_refund(
    idem: IdemUser,
    refund_id: uuid.UUID,
    body: RefundDecision,
    request: Request,
    uow: Uow,
    principal: ApproveRefund,
    _s: StepUp,
) -> Response:
    """Approving takes the money off the bill and sends it back through the provider."""
    ctx = principal.tenant(request)
    await refunds.decide(uow, ctx, refund_id, body.approve)
    return await _refund(idem, uow, ctx, refund_id, 200)


@router.post("/refunds/{refund_id}/retry", response_model=OnlineRefundOut)
async def retry_refund(
    idem: IdemUser, refund_id: uuid.UUID, request: Request, uow: Uow, principal: ApproveRefund, _s: StepUp
) -> Response:
    ctx = principal.tenant(request)
    await refunds.retry(uow, ctx, refund_id)
    return await _refund(idem, uow, ctx, refund_id, 200)


@router.post("/webhooks/{connection_id}", response_model=WebhookReceived)
async def notice(connection_id: uuid.UUID, request: Request, uow: Uow) -> dict[str, str]:
    """A provider's signed notice (no session; the signature is the check). It only makes
    Diyneco ask the provider again."""
    body = await request.body()
    headers = {k.lower(): v for k, v in request.headers.items()}
    return await notices.receive(state_of(request), uow, connection_id, headers, body)


# --- The guest's phone ----------------------------------------------------------------------


@customer_router.get("/stays/{stay_id}/pay", response_model=PayOptions)
async def stay_options(stay_id: uuid.UUID, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, stay = await guest_phones.enter(uow, me.id, stay_id)
    s = uow.session
    return await collect.options(state_of(request), s, ctx, await collect.stay_bill(s, ctx, stay))


@customer_router.post("/stays/{stay_id}/pay", status_code=201, response_model=GuestPaymentOut)
async def pay_stay(
    idem: IdemUser, stay_id: uuid.UUID, body: PayIn, request: Request, uow: Uow, me: Me
) -> Response:
    """Opens the provider's page for my hotel bill, or part of it."""
    await _limit(request, "online_payment", str(me.id))
    ctx, stay = await guest_phones.enter(uow, me.id, stay_id)
    bill = await collect.stay_bill(uow.session, ctx, stay)
    out = await collect.start(state_of(request), uow, ctx, me.id, bill, body.model_dump())
    return await idem.complete(uow, 201, GuestPaymentOut.model_validate(out).model_dump(mode="json"))


async def _table_check(uow: Uow, customer_id: uuid.UUID, token: str) -> tuple[TenantContext, Check]:
    t = await table_orders.enter(uow, customer_id, token)
    c = await table_orders.my_bill(uow.session, t, customer_id)
    if c is None:
        raise AppError("NOT_FOUND", "There is no open bill of yours at this table.")
    return t.ctx, c


@customer_router.get("/tables/{token}/pay", response_model=PayOptions)
async def table_options(token: str, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, c = await _table_check(uow, me.id, token)
    s = uow.session
    return await collect.options(state_of(request), s, ctx, await collect.check_bill(s, ctx, c))


@customer_router.post("/tables/{token}/pay", status_code=201, response_model=GuestPaymentOut)
async def pay_table(idem: IdemUser, token: str, body: PayIn, request: Request, uow: Uow, me: Me) -> Response:
    """Opens the provider's page for our table's bill, or my share of it."""
    await _limit(request, "online_payment", str(me.id))
    ctx, c = await _table_check(uow, me.id, token)
    bill = await collect.check_bill(uow.session, ctx, c)
    out = await collect.start(state_of(request), uow, ctx, me.id, bill, body.model_dump())
    return await idem.complete(uow, 201, GuestPaymentOut.model_validate(out).model_dump(mode="json"))


@customer_router.get("/payments/{payment_id}", response_model=GuestPaymentOut)
async def my_payment(payment_id: uuid.UUID, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    """One of my payments, as the provider sees it now."""
    return await collect.mine(state_of(request), uow, me.id, payment_id)


@customer_router.post("/payments/{payment_id}/test-outcome", response_model=GuestPaymentOut)
async def simulate(
    payment_id: uuid.UUID, body: SimulatedOutcome, request: Request, uow: Uow, me: Me
) -> dict[str, Any]:
    """The test provider's page only (refused in production). No money moves."""
    return await collect.sandbox_outcome(state_of(request), uow, me.id, payment_id, body.outcome)


@customer_router.post("/bookings/{reference}/payment-check", response_model=TravellerBooking)
async def check_booking(reference: str, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    """Asks the provider about my booking's payment; a paid booking is then confirmed."""
    return await marketplace.check_payment(state_of(request), uow, me.id, reference)


@public_router.get(
    "/properties/{slug}/payment-options", response_model=BookingPayOptions, dependencies=Public
)
async def booking_options(slug: str, request: Request, uow: Uow) -> dict[str, Any]:
    """Whether a booking here can be paid online."""
    return await marketplace.payment_options(state_of(request), uow, slug)


# --- Diyneco's admin panel ------------------------------------------------------------------


@admin_router.get("", response_model=AdminOnlinePayments)
async def admin_overview(request: Request, uow: Uow, _p: Metrics) -> dict[str, Any]:
    """Which properties are connected and whether their payments work. No guest data."""
    return await connections.admin_overview(state_of(request), uow.session)


@admin_router.put("/providers/{name}", response_model=AdminOnlinePayments)
async def switch(
    name: str, body: ProviderSwitch, request: Request, uow: Uow, principal: Billing, _s: StepUp
) -> dict[str, Any]:
    """Pauses a provider for every property, or switches it back on."""
    return await connections.switch(
        state_of(request), uow, principal.platform_actor(request), name, body.enabled, body.note
    )
