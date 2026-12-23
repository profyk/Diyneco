"""Ordering from the table on a guest's phone (D120)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from app.schemas.common import Money, SignedMoney, StrictModel
from app.schemas.gratuity import GratuityOut
from app.schemas.orders import CartLine


class TableOrderIn(StrictModel):
    lines: Annotated[list[CartLine], Field(min_length=1, max_length=50)]
    quoted_total: Money


class TipOffer(StrictModel):
    tip: Money | None = None


class TableItem(BaseModel):
    id: uuid.UUID
    name: str
    quantity: int
    line_total: Money
    status: str
    note: str | None
    by_guest: bool


class TableBill(BaseModel):
    number: int
    server: str
    items: list[TableItem]
    total: Money
    service: Money
    service_bp: int
    vat: Money
    paid: SignedMoney
    due: Money
    tip_offer: Money | None
    bill_requested_at: datetime | None


class TableView(BaseModel):
    property: str
    outlet: str
    table: str
    ordering: Literal["open", "ask_waiter"]
    confirmed_by_waiter: bool
    service: GratuityOut
    bill: TableBill | None


class TableCode(BaseModel):
    id: uuid.UUID
    label: str
    zone: str | None
    url: str
    qr_svg: str


class TableCodeList(BaseModel):
    data: list[TableCode]
