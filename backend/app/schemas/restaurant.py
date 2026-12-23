"""Floor plans, the live floor, walk-ins and the waitlist (D116)."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import StrictModel
from app.schemas.reservations import Phone, Status, Tag

Coord = Annotated[int, Field(ge=0, le=5000, strict=True)]
ObjectKind = Literal[
    "table",
    "wall",
    "zone",
    "door",
    "window",
    "bar",
    "label",
    "plant",
    "stairs",
    "lift",
    "kitchen",
    "till",
    "toilets",
]
Level = Annotated[int, Field(ge=-5, le=100, strict=True)]


class PlanObject(StrictModel):
    """One drawn object. Tables carry the bookable resource they stand for; nothing else does."""

    kind: ObjectKind
    shape: Literal["rect", "circle"] = "rect"
    x: Coord
    y: Coord
    w: Annotated[int, Field(ge=4, le=5000, strict=True)]
    h: Annotated[int, Field(ge=4, le=5000, strict=True)]
    rotation: Annotated[int, Field(ge=0, le=359, strict=True)] = 0
    label: Annotated[str, StringConstraints(max_length=40)] | None = None
    resource_id: uuid.UUID | None = None


class FloorPlanIn(StrictModel):
    name: Annotated[str, StringConstraints(min_length=2, max_length=60)]
    level: Level | None = None
    sort_order: Annotated[int, Field(ge=0, le=100000, strict=True)] | None = None
    width: Annotated[int, Field(ge=200, le=5000, strict=True)]
    height: Annotated[int, Field(ge=200, le=5000, strict=True)]
    objects: Annotated[list[PlanObject], Field(max_length=500)]
    base_version: Annotated[int, Field(ge=0, strict=True)] | None = None


class PlanObjectOut(BaseModel):
    kind: str
    shape: str
    x: int
    y: int
    w: int
    h: int
    rotation: int
    label: str | None
    resource_id: uuid.UUID | None


class FloorPlanOut(BaseModel):
    id: uuid.UUID
    outlet_id: uuid.UUID
    name: str
    level: int
    level_name: str
    sort_order: int
    version_id: uuid.UUID | None
    number: int
    width: int
    height: int
    objects: list[PlanObjectOut]
    saved_at: datetime | None


class FloorPlanList(BaseModel):
    data: list[FloorPlanOut]


class FloorParty(BaseModel):
    id: uuid.UUID
    reference: str
    status: Status
    guest_name: str
    party_size: int
    starts_at: datetime
    ends_at: datetime
    local_time: str
    channel: str


class FloorTable(BaseModel):
    id: uuid.UUID
    label: str
    zone: str | None
    min_capacity: int
    max_capacity: int
    state: Literal["free", "held", "booked", "arrived", "seated", "turnover", "blocked"]
    current: FloorParty | None
    next: FloorParty | None
    block_reason: str | None


WaitStatus = Literal["waiting", "notified", "seated", "left", "cancelled"]


class WaitlistIn(StrictModel):
    guest_name: Annotated[str, StringConstraints(min_length=2, max_length=120)]
    guest_phone: Phone | None = None
    party_size: Annotated[int, Field(ge=1, le=1000, strict=True)]
    quoted_minutes: Annotated[int, Field(ge=0, le=600, strict=True)] | None = None
    preferences: Annotated[list[Tag], Field(max_length=10)] | None = None
    note: Annotated[str, StringConstraints(max_length=500)] | None = None


class WaitlistOut(BaseModel):
    id: uuid.UUID
    outlet_id: uuid.UUID
    guest_name: str
    guest_phone: str | None
    party_size: int
    quoted_minutes: int | None
    preferences: list[str]
    note: str | None
    status: WaitStatus
    reservation_id: uuid.UUID | None
    waited_minutes: int
    notified_at: datetime | None
    created_at: datetime
    version: int


class WaitlistList(BaseModel):
    data: list[WaitlistOut]


class FloorOut(BaseModel):
    outlet_id: uuid.UUID
    at: datetime
    timezone: str
    plans: list[FloorPlanOut]
    tables: list[FloorTable]
    waitlist: list[WaitlistOut]


class WalkInIn(StrictModel):
    party_size: Annotated[int, Field(ge=1, le=1000, strict=True)]
    guest_name: Annotated[str, StringConstraints(min_length=2, max_length=120)] | None = None
    guest_phone: Phone | None = None
    resource_ids: Annotated[list[uuid.UUID], Field(max_length=8)] | None = None
    duration_minutes: Annotated[int, Field(ge=15, le=1440, strict=True)] | None = None
    waitlist_entry_id: uuid.UUID | None = None


class PublicPlanObject(BaseModel):
    kind: str
    shape: str
    x: int
    y: int
    w: int
    h: int
    rotation: int
    label: str | None
    resource_id: uuid.UUID | None


class PublicFloorPlan(BaseModel):
    id: uuid.UUID
    name: str
    level: int
    level_name: str
    width: int
    height: int
    objects: list[PublicPlanObject]


class PublicFloorPlanList(BaseModel):
    data: list[PublicFloorPlan]
