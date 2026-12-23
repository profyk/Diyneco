"""Back-of-house stock (D117). Quantities are whole thousandths of the item's unit: 750 ml of a
litre is 750, two bottles are 2000."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import Money, StrictModel
from app.schemas.restaurant_service import Person, Reason

Milli = Annotated[int, Field(ge=0, le=10**9, strict=True)]
SomeMilli = Annotated[int, Field(ge=1, le=10**9, strict=True)]
StockName = Annotated[str, StringConstraints(min_length=2, max_length=120)]
Area = Literal["kitchen", "bar", "store"]
Unit = Literal["each", "kg", "l", "bottle", "case", "portion"]


class SupplierIn(StrictModel):
    name: StockName
    phone: Annotated[str, StringConstraints(max_length=40)] | None = None
    email: Annotated[str, StringConstraints(max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")] | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class SupplierOut(BaseModel):
    id: uuid.UUID
    name: str
    phone: str | None
    email: str | None
    note: str | None


class SupplierList(BaseModel):
    data: list[SupplierOut]


class StockItemIn(StrictModel):
    name: StockName
    area: Area
    unit: Unit
    supplier_id: uuid.UUID | None = None
    reorder_milli: Milli = 0
    par_milli: Milli = 0


class StockItemOut(BaseModel):
    id: uuid.UUID
    name: str
    area: Area
    unit: Unit
    supplier: Person | None
    on_hand_milli: int
    reorder_milli: int
    par_milli: int
    low: bool
    to_order_milli: int
    unit_cost: Money
    value: Money


class StockList(BaseModel):
    data: list[StockItemOut]
    low: int
    value: Money


class ReceiveLine(StrictModel):
    stock_item_id: uuid.UUID
    quantity_milli: SomeMilli
    unit_cost: Money


class ReceiveIn(StrictModel):
    supplier_id: uuid.UUID | None = None
    reference: Annotated[str, StringConstraints(max_length=60)] | None = None
    lines: Annotated[list[ReceiveLine], Field(min_length=1, max_length=200)]


class WasteIn(StrictModel):
    stock_item_id: uuid.UUID
    quantity_milli: SomeMilli
    reason: Reason


class CountLine(StrictModel):
    stock_item_id: uuid.UUID
    counted_milli: Milli


class StockCountIn(StrictModel):
    lines: Annotated[list[CountLine], Field(min_length=1, max_length=500)]
    note: Annotated[str, StringConstraints(max_length=200)] | None = None


class StockMovementOut(BaseModel):
    id: uuid.UUID
    kind: Literal["received", "sold", "returned", "wasted", "counted"]
    quantity_milli: int
    balance_milli: int
    unit_cost: Money
    reference: str | None
    reason: str | None
    at: datetime


class StockMovementList(BaseModel):
    data: list[StockMovementOut]


class RecipeLineIn(StrictModel):
    stock_item_id: uuid.UUID
    quantity_milli: SomeMilli


class RecipeIn(StrictModel):
    is_alcohol: bool
    lines: Annotated[list[RecipeLineIn], Field(max_length=50)]


class RecipeLineOut(BaseModel):
    stock_item_id: uuid.UUID
    name: str
    unit: Unit
    quantity_milli: int


class RecipeOut(BaseModel):
    menu_item_id: uuid.UUID
    name: str
    price: Money
    is_alcohol: bool
    lines: list[RecipeLineOut]
    cost: Money


class RecipeList(BaseModel):
    data: list[RecipeOut]
