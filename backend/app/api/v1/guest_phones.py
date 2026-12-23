"""/customer/stays: a traveller's own phone on their stay, beside the room tablet (D118). It
answers from the same services as /guest, so phone and tablet always agree. The stay in the path
is checked against the signed-in traveller on every call."""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request, Response

from app.api.deps import IdemUser, Uow, _limit, state_of
from app.api.v1.marketplace import Me
from app.schemas.feedback import FeedbackCreate, FeedbackList, FeedbackOut
from app.schemas.orders import (
    GuestFolio,
    GuestInfo,
    GuestMenu,
    OrderList,
    OrderPlaced,
    PlaceOrder,
    Quote,
    QuoteRequest,
)
from app.schemas.phones import AskFor, JoinStay, MyStay, MyStays
from app.schemas.requests import GuestRequestCreate, GuestRequestList, GuestRequestOut
from app.schemas.table_orders import TipOffer
from app.services import feedback, guest, orders, requests
from app.services import guest_phones as svc

router = APIRouter(prefix="/customer/stays", tags=["customer stays"])


@router.get("", response_model=MyStays)
async def my_stays(uow: Uow, me: Me) -> dict[str, Any]:
    """My stays that are coming up or going on now. An ended stay is gone from here at once."""
    return {"data": await svc.my_stays(uow, me.id)}


@router.post("/join", response_model=MyStays)
async def join(body: JoinStay, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    """Joins the stay whose room tablet shows this code."""
    await _limit(request, "phone_code", str(me.id))
    await svc.join(state_of(request), uow, me.id, body.code)
    return {"data": await svc.my_stays(uow, me.id)}


@router.post("/{stay_id}/check-in", response_model=MyStay)
async def check_in(stay_id: uuid.UUID, body: AskFor, uow: Uow, me: Me) -> dict[str, Any]:
    """Tells reception I am here. They check my ID and hand over the room."""
    return await svc.ask(uow, me.id, stay_id, "check_in", body.wanted)


@router.post("/{stay_id}/check-out", response_model=MyStay)
async def check_out(stay_id: uuid.UUID, body: AskFor, uow: Uow, me: Me) -> dict[str, Any]:
    """Tells reception I am leaving. They settle the bill and close the stay."""
    return await svc.ask(uow, me.id, stay_id, "check_out", body.wanted)


@router.post("/{stay_id}/tip", response_model=MyStay)
async def tip(stay_id: uuid.UUID, body: TipOffer, uow: Uow, me: Me) -> dict[str, Any]:
    """What I would like to leave for the team; nothing takes it back."""
    return await svc.offer_tip(uow, me.id, stay_id, body.model_dump()["tip"])


@router.post("/{stay_id}/leave", status_code=204)
async def leave(stay_id: uuid.UUID, uow: Uow, me: Me) -> Response:
    """Removes my phone from a stay I joined with a code."""
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    await svc.leave(uow, ctx, stay, me.id)
    return Response(status_code=204)


@router.get("/{stay_id}/menu", response_model=GuestMenu)
async def menu(stay_id: uuid.UUID, request: Request, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, _ = await svc.enter(uow, me.id, stay_id)
    return await guest.menu(state_of(request), uow, ctx)


@router.post("/{stay_id}/orders/quote", response_model=Quote)
async def quote(stay_id: uuid.UUID, body: QuoteRequest, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    return await orders.quote(uow, ctx, stay.room_id, body.model_dump()["lines"])


@router.post("/{stay_id}/orders", status_code=201, response_model=OrderPlaced)
async def place_order(idem: IdemUser, stay_id: uuid.UUID, body: PlaceOrder, uow: Uow, me: Me) -> Response:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    result = await orders.place(
        uow,
        ctx,
        room_id=stay.room_id,
        body=body.model_dump(),
        idempotency_key=idem.key,
        placed_by_user=None,
        customer_id=me.id,
    )
    return await idem.complete(uow, 201, OrderPlaced.model_validate(result).model_dump(mode="json"))


@router.get("/{stay_id}/orders", response_model=OrderList)
async def my_orders(stay_id: uuid.UUID, uow: Uow, me: Me) -> dict[str, Any]:
    """Every order of the stay, from whichever screen it was placed."""
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    rows = await orders.list_orders(uow, ctx, stay_id=stay.id, limit=200)
    return {"data": [p for _, p in rows[:200]], "next_cursor": None}


@router.get("/{stay_id}/folio", response_model=GuestFolio)
async def my_folio(stay_id: uuid.UUID, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    return await guest.folio(uow, ctx, stay)


@router.get("/{stay_id}/requests", response_model=GuestRequestList)
async def my_requests(stay_id: uuid.UUID, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    return {"data": await requests.for_stay(uow, ctx, stay.id)}


@router.post("/{stay_id}/requests", status_code=201, response_model=GuestRequestOut)
async def ask(idem: IdemUser, stay_id: uuid.UUID, body: GuestRequestCreate, uow: Uow, me: Me) -> Response:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    result = await requests.create_from_room(
        uow, ctx, stay.room_id, stay, None, body.model_dump(), customer_id=me.id
    )
    return await idem.complete(uow, 201, GuestRequestOut.model_validate(result).model_dump(mode="json"))


@router.post("/{stay_id}/requests/{request_id}/cancel", response_model=GuestRequestOut)
async def cancel_request(
    idem: IdemUser, stay_id: uuid.UUID, request_id: uuid.UUID, uow: Uow, me: Me
) -> Response:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    result = await requests.cancel_by_guest(uow, ctx, request_id, stay.id)
    return await idem.complete(uow, 200, GuestRequestOut.model_validate(result).model_dump(mode="json"))


@router.get("/{stay_id}/feedback", response_model=FeedbackList)
async def my_feedback(stay_id: uuid.UUID, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    return {"data": await feedback.for_stay(uow, ctx, stay.id)}


@router.post("/{stay_id}/feedback", status_code=201, response_model=FeedbackOut)
async def give_feedback(
    idem: IdemUser, stay_id: uuid.UUID, body: FeedbackCreate, uow: Uow, me: Me
) -> Response:
    ctx, stay = await svc.enter(uow, me.id, stay_id)
    result = await feedback.give(uow, ctx, stay, body.model_dump())
    return await idem.complete(uow, 201, FeedbackOut.model_validate(result).model_dump(mode="json"))


@router.get("/{stay_id}/info", response_model=GuestInfo)
async def info(stay_id: uuid.UUID, uow: Uow, me: Me) -> dict[str, Any]:
    ctx, _ = await svc.enter(uow, me.id, stay_id)
    return await guest.info(uow, ctx)
