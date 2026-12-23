"""Back-of-house stock (D117): stock.read to look, stock.manage to change."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request, Response

from app.api.deps import IdemUser, Principal, Uow, require_permission
from app.schemas.stock import (
    ReceiveIn,
    RecipeIn,
    RecipeList,
    RecipeOut,
    StockCountIn,
    StockItemIn,
    StockItemOut,
    StockList,
    StockMovementList,
    SupplierIn,
    SupplierList,
    SupplierOut,
    WasteIn,
)
from app.services.restaurant import stock

router = APIRouter(prefix="/stock", tags=["stock"])

Read = Annotated[Principal, Depends(require_permission("stock.read"))]
Manage = Annotated[Principal, Depends(require_permission("stock.manage"))]


async def _done(idem: Any, uow: Uow, result: dict[str, Any]) -> Response:
    response: Response = await idem.complete(
        uow, 200, StockList.model_validate(result).model_dump(mode="json")
    )
    return response


@router.get("/items", response_model=StockList)
async def items(request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return await stock.list_items(uow, principal.tenant(request))


@router.post("/items", status_code=201, response_model=StockItemOut)
async def add_item(body: StockItemIn, request: Request, uow: Uow, principal: Manage) -> dict[str, Any]:
    return await stock.put_item(uow, principal.tenant(request), None, body.model_dump())


@router.put("/items/{item_id}", response_model=StockItemOut)
async def edit_item(
    item_id: uuid.UUID, body: StockItemIn, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    return await stock.put_item(uow, principal.tenant(request), item_id, body.model_dump())


@router.delete("/items/{item_id}", status_code=204)
async def remove_item(item_id: uuid.UUID, request: Request, uow: Uow, principal: Manage) -> Response:
    await stock.delete_item(uow, principal.tenant(request), item_id)
    return Response(status_code=204)


@router.get("/items/{item_id}/movements", response_model=StockMovementList)
async def item_movements(item_id: uuid.UUID, request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return {"data": await stock.movements(uow, principal.tenant(request), item_id)}


@router.get("/suppliers", response_model=SupplierList)
async def suppliers(request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return {"data": await stock.list_suppliers(uow, principal.tenant(request))}


@router.post("/suppliers", status_code=201, response_model=SupplierOut)
async def add_supplier(body: SupplierIn, request: Request, uow: Uow, principal: Manage) -> dict[str, Any]:
    return await stock.put_supplier(uow, principal.tenant(request), None, body.model_dump())


@router.put("/suppliers/{supplier_id}", response_model=SupplierOut)
async def edit_supplier(
    supplier_id: uuid.UUID, body: SupplierIn, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    return await stock.put_supplier(uow, principal.tenant(request), supplier_id, body.model_dump())


@router.post("/receipts", response_model=StockList)
async def receive(idem: IdemUser, body: ReceiveIn, request: Request, uow: Uow, principal: Manage) -> Response:
    return await _done(idem, uow, await stock.receive(uow, principal.tenant(request), body.model_dump()))


@router.post("/waste", response_model=StockList)
async def waste(idem: IdemUser, body: WasteIn, request: Request, uow: Uow, principal: Manage) -> Response:
    return await _done(idem, uow, await stock.waste(uow, principal.tenant(request), body.model_dump()))


@router.post("/counts", response_model=StockList)
async def count(
    idem: IdemUser, body: StockCountIn, request: Request, uow: Uow, principal: Manage
) -> Response:
    return await _done(idem, uow, await stock.count(uow, principal.tenant(request), body.model_dump()))


@router.get("/recipes", response_model=RecipeList)
async def recipes(request: Request, uow: Uow, principal: Read) -> dict[str, Any]:
    return {"data": await stock.list_recipes(uow, principal.tenant(request))}


@router.put("/recipes/{menu_item_id}", response_model=RecipeOut)
async def put_recipe(
    menu_item_id: uuid.UUID, body: RecipeIn, request: Request, uow: Uow, principal: Manage
) -> dict[str, Any]:
    return await stock.put_recipe(uow, principal.tenant(request), menu_item_id, body.model_dump())
