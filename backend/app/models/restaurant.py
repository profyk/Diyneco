"""Restaurant service: bills, tills, tips and stock (migration 0052, D117)."""

from __future__ import annotations

from typing import Any

from sqlalchemy import text

from app.models.base import (
    JSONB,
    UUID,
    Base,
    BigInteger,
    Mapped,
    SmallInteger,
    date,
    datetime,
    mapped_column,
    uuid,
)
from app.models.base import created_at as _created
from app.models.base import currency as _currency
from app.models.base import money as _money
from app.models.base import pk as _pk
from app.models.base import updated_at as _updated


class CheckSequence(Base):
    __tablename__ = "check_sequences"
    hotel_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    next_number: Mapped[int] = mapped_column(BigInteger, server_default=text("1001"))


class Check(Base):
    __tablename__ = "checks"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    outlet_id: Mapped[uuid.UUID]
    number: Mapped[int] = mapped_column(BigInteger)
    kind: Mapped[str]
    label: Mapped[str | None]
    resource_id: Mapped[uuid.UUID | None]
    reservation_id: Mapped[uuid.UUID | None]
    covers: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    server_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(server_default=text("'open'"))
    currency: Mapped[str] = _currency()
    service_bp: Mapped[int] = mapped_column(server_default=text("0"))  # included service, D119
    tip_offer_minor: Mapped[int | None] = mapped_column(BigInteger)
    bill_requested_at: Mapped[datetime | None]
    age_checked_by: Mapped[uuid.UUID | None]
    age_checked_at: Mapped[datetime | None]
    void_reason: Mapped[str | None]
    opened_by: Mapped[uuid.UUID | None]
    closed_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class CheckItem(Base):
    __tablename__ = "check_items"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    check_id: Mapped[uuid.UUID]
    menu_item_id: Mapped[uuid.UUID]
    station_id: Mapped[uuid.UUID]
    name: Mapped[str]
    charge_category: Mapped[str]
    unit_price_minor: Mapped[int] = _money()
    quantity: Mapped[int]
    line_total_minor: Mapped[int] = _money()
    vat_rate_bp: Mapped[int]
    vat_minor: Mapped[int] = _money()
    modifiers: Mapped[list[Any]] = mapped_column(JSONB, server_default=text("'[]'"))
    note: Mapped[str | None]
    seat: Mapped[int | None] = mapped_column(SmallInteger)
    course: Mapped[int] = mapped_column(SmallInteger, server_default=text("1"))
    status: Mapped[str] = mapped_column(server_default=text("'new'"))
    added_by: Mapped[uuid.UUID | None]
    customer_id: Mapped[uuid.UUID | None]  # ordered by this guest on their phone, D120
    sent_at: Mapped[datetime | None]
    ready_at: Mapped[datetime | None]
    served_at: Mapped[datetime | None]
    voided_at: Mapped[datetime | None]
    voided_by: Mapped[uuid.UUID | None]
    void_reason: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class CheckPayment(Base):
    __tablename__ = "check_payments"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    check_id: Mapped[uuid.UUID]
    shift_id: Mapped[uuid.UUID | None]
    method: Mapped[str]
    amount_minor: Mapped[int] = _money()
    tip_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    tendered_minor: Mapped[int | None] = mapped_column(BigInteger)
    currency: Mapped[str] = _currency()
    terminal_reference: Mapped[str | None]
    guest_payment_id: Mapped[uuid.UUID | None]  # paid on the guest's phone (D121)
    stay_id: Mapped[uuid.UUID | None]
    reverses_id: Mapped[uuid.UUID | None]
    reason: Mapped[str | None]
    business_date: Mapped[date]
    taken_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class TillShift(Base):
    __tablename__ = "till_shifts"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    outlet_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(server_default=text("'open'"))
    currency: Mapped[str] = _currency()
    float_minor: Mapped[int] = _money()
    expected_cash_minor: Mapped[int | None] = mapped_column(BigInteger)
    counted_cash_minor: Mapped[int | None] = mapped_column(BigInteger)
    expected_card_minor: Mapped[int | None] = mapped_column(BigInteger)
    counted_card_minor: Mapped[int | None] = mapped_column(BigInteger)
    note: Mapped[str | None]
    counted_at: Mapped[datetime | None]
    approved_by: Mapped[uuid.UUID | None]
    approved_at: Mapped[datetime | None]
    approval_note: Mapped[str | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class TillMovement(Base):
    __tablename__ = "till_movements"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    shift_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    amount_minor: Mapped[int] = _money()
    reason: Mapped[str]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class TipEntry(Base):
    __tablename__ = "tip_entries"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    outlet_id: Mapped[uuid.UUID]
    user_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    amount_minor: Mapped[int] = _money()
    currency: Mapped[str] = _currency()
    payment_id: Mapped[uuid.UUID | None]
    movement_id: Mapped[uuid.UUID | None]
    batch_id: Mapped[uuid.UUID | None]
    paid_by: Mapped[str | None]
    source: Mapped[str] = mapped_column(server_default=text("'tip'"))  # or service, D119
    note: Mapped[str | None]
    business_date: Mapped[date]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()


class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    name: Mapped[str]
    phone: Mapped[str | None]
    email: Mapped[str | None]
    note: Mapped[str | None]
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class StockItem(Base):
    __tablename__ = "stock_items"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    name: Mapped[str]
    area: Mapped[str]
    unit: Mapped[str]
    supplier_id: Mapped[uuid.UUID | None]
    on_hand_milli: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    reorder_milli: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    par_milli: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    unit_cost_minor: Mapped[int] = mapped_column(BigInteger, server_default=text("0"))
    currency: Mapped[str] = _currency()
    deleted_at: Mapped[datetime | None]
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = _updated()


class RecipeLine(Base):
    __tablename__ = "recipe_lines"
    hotel_id: Mapped[uuid.UUID]
    menu_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    stock_item_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    quantity_milli: Mapped[int] = mapped_column(BigInteger)


class StockMovement(Base):
    __tablename__ = "stock_movements"
    id: Mapped[uuid.UUID] = _pk()
    hotel_id: Mapped[uuid.UUID]
    stock_item_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    quantity_milli: Mapped[int] = mapped_column(BigInteger)
    balance_milli: Mapped[int] = mapped_column(BigInteger)
    unit_cost_minor: Mapped[int] = _money()
    supplier_id: Mapped[uuid.UUID | None]
    check_item_id: Mapped[uuid.UUID | None]
    reference: Mapped[str | None]
    reason: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]
    created_at: Mapped[datetime] = _created()
