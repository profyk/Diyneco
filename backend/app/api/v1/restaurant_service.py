"""Restaurant service (D117): bills and bar tabs, payments, tills, tips and sales.

service.use: open bills, order, take payment, run your own till. service.manage: void what was
sent, reverse payments, see and approve every till, pay out tips. Money and orders are
idempotent. /kitchen/tickets is the kitchen and bar side, with the kitchen display's rules."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel

from app.api.deps import IdemUser, Principal, Uow, require_permission
from app.api.v1.kitchen import BoardViewer, KitchenUpdate, _stations
from app.schemas.restaurant_service import (
    ApproveIn,
    BillList,
    BillOpen,
    BillOut,
    BillReason,
    CheckChange,
    CheckItemsIn,
    CheckPaymentIn,
    CountIn,
    KitchenTickets,
    MovementIn,
    SalesOut,
    SendIn,
    ServeIn,
    ServiceIn,
    ShiftIn,
    ShiftList,
    ShiftOut,
    TeamList,
    TipPayoutIn,
    TipShareIn,
    TipsOut,
    VoidIn,
    VoidItemIn,
)
from app.services.restaurant import cash_up, checks, sales, takings, team, tickets, tips

router = APIRouter(tags=["restaurant service"])

Use = Annotated[Principal, Depends(require_permission("service.use"))]
Manager = Annotated[Principal, Depends(require_permission("service.manage"))]


def _manages(p: Principal) -> bool:
    return "service.manage" in p.permissions


async def _done(
    idem: Any, uow: Uow, model: type[BaseModel], result: dict[str, Any], status: int = 200
) -> Response:
    response: Response = await idem.complete(
        uow, status, model.model_validate(result).model_dump(mode="json")
    )
    return response


@router.get("/service/team", response_model=TeamList)
async def the_team(request: Request, uow: Uow, principal: Use) -> dict[str, Any]:
    return {"data": await team.team(uow, principal.tenant(request))}


# --- Bills -------------------------------------------------------------------------------------


@router.get("/outlets/{outlet_id}/checks", response_model=BillList)
async def bills(
    outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Use, closed: bool = False
) -> dict[str, Any]:
    return {"data": await checks.list_checks(uow, principal.tenant(request), outlet_id, closed=closed)}


@router.post("/outlets/{outlet_id}/checks", status_code=201, response_model=BillOut)
async def open_bill(
    idem: IdemUser, outlet_id: uuid.UUID, body: BillOpen, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await checks.open_check(uow, principal.tenant(request), outlet_id, body.model_dump())
    return await _done(idem, uow, BillOut, result, 201)


@router.get("/checks/{check_id}", response_model=BillOut)
async def bill(check_id: uuid.UUID, request: Request, uow: Uow, principal: Use) -> dict[str, Any]:
    return await checks.get_check(uow, principal.tenant(request), check_id)


@router.patch("/checks/{check_id}", response_model=BillOut)
async def change_bill(
    check_id: uuid.UUID, body: CheckChange, request: Request, uow: Uow, principal: Use
) -> dict[str, Any]:
    return await checks.change_check(uow, principal.tenant(request), check_id, body.model_dump())


@router.post("/checks/{check_id}/items", response_model=BillOut)
async def order_items(
    idem: IdemUser, check_id: uuid.UUID, body: CheckItemsIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await checks.add_items(uow, principal.tenant(request), check_id, body.model_dump())
    return await _done(idem, uow, BillOut, result)


@router.post("/checks/{check_id}/send", response_model=BillOut)
async def send_items(
    idem: IdemUser, check_id: uuid.UUID, body: SendIn, request: Request, uow: Uow, principal: Use
) -> Response:
    return await _done(
        idem,
        uow,
        BillOut,
        await checks.send(uow, principal.tenant(request), check_id, body.course, body.age_confirmed),
    )


@router.post("/checks/{check_id}/service", response_model=BillOut)
async def include_service(
    idem: IdemUser, check_id: uuid.UUID, body: ServiceIn, request: Request, uow: Uow, principal: Manager
) -> Response:
    """A manager takes the included service off this bill, or puts it back, with a reason."""
    result = await checks.set_service(uow, principal.tenant(request), check_id, body.include, body.reason)
    return await _done(idem, uow, BillOut, result)


@router.post("/checks/{check_id}/serve", response_model=BillOut)
async def serve_items(
    idem: IdemUser, check_id: uuid.UUID, body: ServeIn, request: Request, uow: Uow, principal: Use
) -> Response:
    return await _done(
        idem, uow, BillOut, await checks.serve(uow, principal.tenant(request), check_id, body.item_ids)
    )


@router.post("/checks/{check_id}/items/{item_id}/void", response_model=BillOut)
async def void_bill_item(
    idem: IdemUser,
    check_id: uuid.UUID,
    item_id: uuid.UUID,
    body: VoidItemIn,
    request: Request,
    uow: Uow,
    principal: Use,
) -> Response:
    result = await checks.void_item(
        uow,
        principal.tenant(request),
        check_id,
        item_id,
        body.reason,
        body.restock,
        manager=_manages(principal),
    )
    return await _done(idem, uow, BillOut, result)


@router.post("/checks/{check_id}/void", response_model=BillOut)
async def void_bill(
    idem: IdemUser, check_id: uuid.UUID, body: VoidIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await checks.void_check(
        uow, principal.tenant(request), check_id, body.reason, body.restock, manager=_manages(principal)
    )
    return await _done(idem, uow, BillOut, result)


@router.post("/checks/{check_id}/payments", response_model=BillOut)
async def pay_bill(
    idem: IdemUser, check_id: uuid.UUID, body: CheckPaymentIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await takings.pay(uow, principal.tenant(request), check_id, body.model_dump())
    return await _done(idem, uow, BillOut, result)


@router.post("/checks/{check_id}/payments/{payment_id}/reverse", response_model=BillOut)
async def reverse_payment(
    idem: IdemUser,
    check_id: uuid.UUID,
    payment_id: uuid.UUID,
    body: BillReason,
    request: Request,
    uow: Uow,
    principal: Manager,
) -> Response:
    result = await takings.reverse(uow, principal.tenant(request), check_id, payment_id, body.reason)
    return await _done(idem, uow, BillOut, result)


# --- Kitchen and bar ---------------------------------------------------------------------------


@router.get("/kitchen/tickets", response_model=KitchenTickets)
async def station_tickets(request: Request, uow: Uow, principal: BoardViewer) -> dict[str, Any]:
    stations = await _stations(request, uow, principal)
    return {"data": await tickets.tickets(uow, principal.tenant(request), stations)}


@router.post("/kitchen/tickets/{item_id}/{action}", response_model=KitchenTickets)
async def ticket_step(
    idem: IdemUser,
    item_id: uuid.UUID,
    action: Literal["start", "ready", "unready"],
    request: Request,
    uow: Uow,
    principal: KitchenUpdate,
) -> Response:
    ctx, stations = principal.tenant(request), await _stations(request, uow, principal)
    await tickets.step(uow, ctx, item_id, action, stations)
    return await _done(idem, uow, KitchenTickets, {"data": await tickets.tickets(uow, ctx, stations)})


# --- Tills and cash-up -------------------------------------------------------------------------


@router.get("/outlets/{outlet_id}/tills", response_model=ShiftList)
async def tills(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Use) -> dict[str, Any]:
    ctx = principal.tenant(request)
    return {"data": await cash_up.list_shifts(uow, ctx, outlet_id, manager=_manages(principal))}


@router.post("/outlets/{outlet_id}/tills", status_code=201, response_model=ShiftOut)
async def open_till(
    idem: IdemUser, outlet_id: uuid.UUID, body: ShiftIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await cash_up.open_shift(
        uow, principal.tenant(request), outlet_id, body.float.model_dump(), manager=_manages(principal)
    )
    return await _done(idem, uow, ShiftOut, result, 201)


@router.post("/tills/{shift_id}/movements", response_model=ShiftOut)
async def move_cash(
    idem: IdemUser, shift_id: uuid.UUID, body: MovementIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await cash_up.move_cash(
        uow, principal.tenant(request), shift_id, body.model_dump(), manager=_manages(principal)
    )
    return await _done(idem, uow, ShiftOut, result)


@router.post("/tills/{shift_id}/count", response_model=ShiftOut)
async def count_till(
    idem: IdemUser, shift_id: uuid.UUID, body: CountIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await cash_up.count(
        uow, principal.tenant(request), shift_id, body.model_dump(), manager=_manages(principal)
    )
    return await _done(idem, uow, ShiftOut, result)


@router.post("/tills/{shift_id}/approve", response_model=ShiftOut)
async def approve_till(
    idem: IdemUser, shift_id: uuid.UUID, body: ApproveIn, request: Request, uow: Uow, principal: Manager
) -> Response:
    return await _done(
        idem, uow, ShiftOut, await cash_up.approve(uow, principal.tenant(request), shift_id, body.note)
    )


# --- Tips and sales ----------------------------------------------------------------------------


@router.get("/outlets/{outlet_id}/tips", response_model=TipsOut)
async def outlet_tips(outlet_id: uuid.UUID, request: Request, uow: Uow, principal: Use) -> dict[str, Any]:
    return await tips.balances(uow, principal.tenant(request), outlet_id, manager=_manages(principal))


@router.post("/outlets/{outlet_id}/tips/share", response_model=TipsOut)
async def share_tips(
    idem: IdemUser, outlet_id: uuid.UUID, body: TipShareIn, request: Request, uow: Uow, principal: Use
) -> Response:
    result = await tips.share(
        uow, principal.tenant(request), outlet_id, body.model_dump(), manager=_manages(principal)
    )
    return await _done(idem, uow, TipsOut, result)


@router.post("/outlets/{outlet_id}/tips/payouts", response_model=TipsOut)
async def pay_tips(
    idem: IdemUser, outlet_id: uuid.UUID, body: TipPayoutIn, request: Request, uow: Uow, principal: Manager
) -> Response:
    result = await tips.pay_out(uow, principal.tenant(request), outlet_id, body.model_dump())
    return await _done(idem, uow, TipsOut, result)


@router.get("/outlets/{outlet_id}/sales", response_model=SalesOut)
async def outlet_sales(
    outlet_id: uuid.UUID, start: date, end: date, request: Request, uow: Uow, principal: Manager
) -> dict[str, Any]:
    return await sales.report(uow, principal.tenant(request), outlet_id, start, end)
