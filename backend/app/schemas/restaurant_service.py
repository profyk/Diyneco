"""Bills, tickets, payments, tills, tips and sales (D117)."""

from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import Money, SignedMoney, StrictModel

Reason = Annotated[str, StringConstraints(min_length=2, max_length=200)]
Label = Annotated[str, StringConstraints(min_length=1, max_length=60)]
Covers = Annotated[int, Field(ge=1, le=1000, strict=True)]
Note = Annotated[str, StringConstraints(max_length=500)]
Course = Annotated[int, Field(ge=1, le=9, strict=True)]
ItemStatus = Literal["new", "sent", "preparing", "ready", "served", "voided"]


class Person(BaseModel):
    id: uuid.UUID
    name: str


class TeamList(BaseModel):
    data: list[Person]


# --- Bills -------------------------------------------------------------------------------------


class BillOpen(StrictModel):
    """A table's bill (resource_id) or a bar tab (label), never both."""

    resource_id: uuid.UUID | None = None
    label: Label | None = None
    covers: Covers | None = None


class CheckChange(StrictModel):
    resource_id: uuid.UUID | None = None
    label: Label | None = None
    covers: Covers | None = None
    server_id: uuid.UUID | None = None


class CheckLineIn(StrictModel):
    menu_item_id: uuid.UUID
    quantity: Annotated[int, Field(ge=1, strict=True)]
    modifier_option_ids: Annotated[list[uuid.UUID], Field(max_length=30)] | None = None
    note: Annotated[str, StringConstraints(max_length=200)] | None = None
    seat: Covers | None = None
    course: Course | None = None


class CheckItemsIn(StrictModel):
    lines: Annotated[list[CheckLineIn], Field(min_length=1, max_length=50)]
    send: bool = False
    age_confirmed: bool = False


class SendIn(StrictModel):
    course: Course | None = None
    age_confirmed: bool = False


class ServiceIn(StrictModel):
    include: bool
    reason: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=200)]


class ServeIn(StrictModel):
    item_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]


class VoidItemIn(StrictModel):
    reason: Annotated[str, StringConstraints(max_length=200)] | None = None
    restock: bool = False


class VoidIn(StrictModel):
    reason: Reason
    restock: bool = False


class BillReason(StrictModel):
    reason: Reason


class CheckPaymentIn(StrictModel):
    method: Literal["cash", "card_terminal", "room_charge"]
    amount: Money | None = None  # leave out to pay everything still owed
    tip: Money | None = None
    tendered: Money | None = None  # the cash handed over, to work out the change
    terminal_reference: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9-]{4,20}$")] | None = None
    room_number: Annotated[str, StringConstraints(min_length=1, max_length=20)] | None = None
    surname: Annotated[str, StringConstraints(min_length=1, max_length=120)] | None = None


class TableRef(BaseModel):
    id: uuid.UUID
    label: str


class CheckItemOut(BaseModel):
    id: uuid.UUID
    menu_item_id: uuid.UUID
    name: str
    quantity: int
    unit_price: Money
    line_total: Money
    modifiers: list[dict[str, Any]]
    note: str | None
    seat: int | None
    course: int
    status: ItemStatus
    by_guest: bool  # ordered on a guest's phone (D120)
    void_reason: str | None


class CheckPaymentOut(BaseModel):
    id: uuid.UUID
    method: str
    amount: SignedMoney
    tip: SignedMoney
    change: SignedMoney | None
    terminal_reference: str | None
    reverses_id: uuid.UUID | None
    reversed: bool
    reason: str | None
    at: datetime


class BillOut(BaseModel):
    id: uuid.UUID
    outlet_id: uuid.UUID
    number: int
    kind: Literal["table", "tab"]
    label: str | None
    table: TableRef | None
    reservation_id: uuid.UUID | None
    covers: int
    server: Person
    status: Literal["open", "paid", "voided"]
    age_checked: bool
    void_reason: str | None
    opened_at: datetime
    closed_at: datetime | None
    total: Money  # with the included service
    service: Money
    service_bp: int
    tip_offer: Money | None  # what the guest offered on their phone
    bill_requested_at: datetime | None
    vat: Money
    paid: SignedMoney
    due: Money
    tips: SignedMoney
    items: list[CheckItemOut]
    payments: list[CheckPaymentOut]


class BillList(BaseModel):
    data: list[BillOut]


# --- Kitchen and bar tickets (no prices) -------------------------------------------------------


class TicketItem(BaseModel):
    id: uuid.UUID
    name: str
    quantity: int
    note: str | None
    modifiers: list[dict[str, Any]]
    seat: int | None
    course: int
    station: Person
    status: ItemStatus


class Ticket(BaseModel):
    check_id: uuid.UUID
    number: int
    outlet: str
    place: str
    covers: int
    sent_at: datetime
    items: list[TicketItem]


class KitchenTickets(BaseModel):
    data: list[Ticket]


# --- Tills and cash-up -------------------------------------------------------------------------


class ShiftIn(StrictModel):
    float: Money


class MovementIn(StrictModel):
    kind: Literal["paid_in", "paid_out", "safe_drop"]
    amount: Money
    reason: Reason


class CountIn(StrictModel):
    counted_cash: Money
    counted_card: Money
    note: Note | None = None


class ApproveIn(StrictModel):
    note: Note | None = None


class MovementOut(BaseModel):
    kind: str
    amount: Money
    reason: str
    at: datetime


class ShiftOut(BaseModel):
    """expected_* stay empty for the person counting until they have counted."""

    id: uuid.UUID
    outlet_id: uuid.UUID
    user: Person
    status: Literal["open", "counted", "approved"]
    opened_at: datetime
    float: Money
    movements: list[MovementOut]
    tips: SignedMoney | None
    expected_cash: SignedMoney | None
    expected_card: SignedMoney | None
    counted_cash: Money | None
    counted_card: Money | None
    cash_difference: SignedMoney | None
    card_difference: SignedMoney | None
    note: str | None
    counted_at: datetime | None
    approved_by: str | None
    approved_at: datetime | None
    approval_note: str | None


class ShiftList(BaseModel):
    data: list[ShiftOut]


# --- Tips --------------------------------------------------------------------------------------


class TipShare(StrictModel):
    user_id: uuid.UUID
    amount: Money


class TipShareIn(StrictModel):
    from_user_id: uuid.UUID
    shares: Annotated[list[TipShare], Field(min_length=1, max_length=50)]
    note: Annotated[str, StringConstraints(max_length=200)] | None = None


class TipPayoutIn(StrictModel):
    user_id: uuid.UUID
    amount: Money
    paid_by: Literal["till", "payroll"]
    shift_id: uuid.UUID | None = None
    note: Annotated[str, StringConstraints(max_length=200)] | None = None


class TipPerson(BaseModel):
    user: Person
    earned: SignedMoney
    shared: SignedMoney
    paid_out: SignedMoney
    owed: SignedMoney


class TipEntryOut(BaseModel):
    user: Person
    kind: Literal["earned", "reversed", "share_out", "share_in", "paid_out"]
    source: Literal["tip", "service"]
    amount: SignedMoney
    paid_by: str | None
    note: str | None
    at: datetime


class TipsOut(BaseModel):
    people: list[TipPerson]
    entries: list[TipEntryOut]


# --- Sales -------------------------------------------------------------------------------------


class MethodSales(BaseModel):
    method: str
    amount: SignedMoney
    tips: SignedMoney


class ServerSales(BaseModel):
    name: str
    bills: int
    amount: SignedMoney
    tips: SignedMoney


class ItemSales(BaseModel):
    name: str
    quantity: int
    amount: Money


class SalesOut(BaseModel):
    start: date
    end: date
    bills: int
    covers: int
    sales: Money
    vat: Money
    tips: SignedMoney
    service: Money  # included service, not part of the sales
    average_per_cover: Money
    voided_items: int
    voided: Money
    by_method: list[MethodSales]
    by_server: list[ServerSales]
    items: list[ItemSales]
