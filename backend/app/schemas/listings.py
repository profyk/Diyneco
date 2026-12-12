"""Marketplace listing and verification (D99)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Annotated, Any, Literal

from pydantic import BaseModel, EmailStr, Field, StringConstraints

from app.schemas.common import StrictModel

Phone = Annotated[str, StringConstraints(pattern=r"^\+[0-9]{6,15}$")]
Text160 = Annotated[str, StringConstraints(min_length=2, max_length=160)]
Text120 = Annotated[str, StringConstraints(min_length=2, max_length=120)]
Text80 = Annotated[str, StringConstraints(min_length=2, max_length=80)]
Code40 = Annotated[str, StringConstraints(min_length=2, max_length=40)]
BusinessType = Literal[
    "sole_proprietor",
    "partnership",
    "private_company",
    "public_company",
    "close_corporation",
    "trust",
    "non_profit",
    "state_owned",
    "other",
]
DocKind = Literal[
    "business_registration",
    "operating_authority",
    "proof_of_address",
    "accommodation_licence",
    "representative_identity",
    "proof_of_authority",
    "bank_confirmation",
    "tax_registration",
    "other",
]
ImageArea = Literal[
    "property", "room", "bathroom", "dining", "pool", "outside", "reception", "facilities", "view", "other"
]
CheckCode = Literal[
    "business_identity",
    "property_existence",
    "operating_authority",
    "address",
    "contact",
    "legal_documents",
    "bank_account",
    "listing_content",
    "physical_inspection",
]
CheckStatus = Literal["pending", "passed", "failed", "not_applicable"]
CaseStatus = Literal[
    "draft", "submitted", "under_review", "more_info_required", "approved", "rejected", "suspended", "expired"
]
Reason = Annotated[str, StringConstraints(min_length=3, max_length=2000)]
Note = Annotated[str, StringConstraints(max_length=1000)]


# --- Hotel side ----------------------------------------------------------------------------


class BusinessIn(StrictModel):
    registered_name: Text160
    trading_name: Text160 | None = None
    registration_number: Code40 | None = None
    business_type: BusinessType
    tax_number: Code40 | None = None
    business_email: EmailStr | None = None
    business_phone: Phone | None = None
    rep_name: Text120
    rep_position: Text80
    rep_email: EmailStr | None = None
    rep_phone: Phone | None = None
    rep_id_number: Annotated[str, StringConstraints(min_length=4, max_length=40)] | None = None
    clear_rep_id_number: bool | None = None
    expected_version: int | None = None


class BusinessOut(BaseModel):
    registered_name: str | None
    trading_name: str | None
    registration_number: str | None
    business_type: str | None
    tax_number: str | None
    business_email: str | None
    business_phone: str | None
    rep_name: str | None
    rep_position: str | None
    rep_email: str | None
    rep_phone: str | None
    has_rep_id_number: bool
    version: int


Amenity = Annotated[str, StringConstraints(min_length=1, max_length=60)]


class ListingIn(StrictModel):
    headline: Annotated[str, StringConstraints(min_length=2, max_length=120)] | None = None
    description: Annotated[str, StringConstraints(min_length=20, max_length=6000)] | None = None
    amenities: Annotated[list[Amenity], Field(max_length=80)] = Field(default_factory=list)
    languages: Annotated[
        list[Annotated[str, StringConstraints(min_length=2, max_length=35)]], Field(max_length=20)
    ] = Field(default_factory=list)
    check_in_from: time | None = None
    check_in_until: time | None = None
    check_out_until: time | None = None
    house_rules: Annotated[str, StringConstraints(max_length=4000)] | None = None
    children_allowed: bool = True
    pets_allowed: bool = False
    smoking_allowed: bool = False
    latitude: Annotated[float, Field(ge=-90, le=90)] | None = None
    longitude: Annotated[float, Field(ge=-180, le=180)] | None = None
    expected_version: int | None = None


class ListingOut(BaseModel):
    headline: str | None
    description: str | None
    amenities: list[str]
    languages: list[str]
    check_in_from: time | None
    check_in_until: time | None
    check_out_until: time | None
    house_rules: str | None
    children_allowed: bool
    pets_allowed: bool
    smoking_allowed: bool
    latitude: float | None
    longitude: float | None
    published: bool
    published_at: datetime | None
    moderation_status: str
    moderation_reason: str | None
    version: int


class PublishIn(StrictModel):
    published: bool


class DocumentOut(BaseModel):
    id: uuid.UUID
    kind: str
    file_name: str
    content_type: str
    size_bytes: int | None
    state: str
    refused_reason: str | None
    scan_status: str
    review_status: str
    review_note: str | None
    reviewed_at: datetime | None
    expires_on: date | None
    created_at: datetime


class DocumentList(BaseModel):
    data: list[DocumentOut]
    next_cursor: str | None = None


class DocumentStart(StrictModel):
    kind: DocKind
    file_name: Annotated[str, StringConstraints(min_length=1, max_length=200)]
    content_type: Annotated[str, StringConstraints(max_length=100)]
    size_bytes: Annotated[int, Field(ge=1, le=50_000_000, strict=True)]
    expires_on: date | None = None


class UploadOut(BaseModel):
    upload_url: str
    method: str
    headers: dict[str, str]
    expires_at: datetime
    max_bytes: int


class DocumentUpload(UploadOut):
    document: DocumentOut


class DownloadOut(BaseModel):
    url: str


class ImageStart(StrictModel):
    content_type: Annotated[str, StringConstraints(max_length=100)]
    size_bytes: Annotated[int, Field(ge=1, le=50_000_000, strict=True)]
    area: ImageArea = "property"
    caption: Annotated[str, StringConstraints(max_length=160)] | None = None
    room_type_id: uuid.UUID | None = None
    sort: Annotated[int, Field(ge=0, le=10_000)] | None = None


class ImagePatch(StrictModel):
    area: ImageArea | None = None
    caption: Annotated[str, StringConstraints(max_length=160)] | None = None
    room_type_id: uuid.UUID | None = None
    sort: Annotated[int, Field(ge=0, le=10_000)] | None = None


class ImageOut(BaseModel):
    id: uuid.UUID
    room_type_id: uuid.UUID | None
    caption: str | None
    area: str
    sort: int
    url: str | None
    processed: bool
    refused: bool
    created_at: datetime


class ImageList(BaseModel):
    data: list[ImageOut]
    next_cursor: str | None = None


class ImageUpload(UploadOut):
    image: ImageOut


class RequirementOut(BaseModel):
    kind: str
    label: str
    help: str | None
    required: bool
    document: DocumentOut | None


class ReadinessItem(BaseModel):
    code: str
    done: bool
    text: str


class CaseCheck(BaseModel):
    code: str
    status: str


class CaseOut(BaseModel):
    id: uuid.UUID
    status: CaseStatus
    status_text: str
    submitted_at: datetime | None
    decided_at: datetime | None
    decision_reason: str | None
    info_requested: str | None
    reverify_on: date | None
    checks: list[CaseCheck]
    version: int


class ListingHotel(BaseModel):
    name: str
    status: str
    country: str
    slug: str


class ListingOverview(BaseModel):
    hotel: ListingHotel
    market_status: Literal["closed", "listing", "live"]
    business: BusinessOut
    listing: ListingOut
    requirements: list[RequirementOut]
    readiness: list[ReadinessItem]
    case: CaseOut | None
    live: bool
    live_slug: str | None


# --- Platform side -------------------------------------------------------------------------


class QueueRow(BaseModel):
    case_id: uuid.UUID
    hotel_id: uuid.UUID
    hotel_name: str
    hotel_code: str
    country: str
    property_type: str | None
    status: str
    submitted_at: datetime | None
    updated_at: datetime
    assigned_to: uuid.UUID | None
    checks_passed: int
    checks_total: int


class QueueList(BaseModel):
    data: list[QueueRow]
    next_cursor: str | None = None


class AdminCheck(BaseModel):
    code: str
    label: str
    status: str
    note: str | None
    checked_by: str | None
    checked_at: datetime | None


class AdminDocument(DocumentOut):
    current: bool
    reviewed_by: str | None


class AdminCaseFacts(BaseModel):
    id: uuid.UUID
    status: str
    submitted_at: datetime | None
    decided_at: datetime | None
    decided_by: str | None
    decision_reason: str | None
    info_requested: str | None
    assigned_to: str | None
    reverify_on: date | None
    version: int


class AdminHotelFacts(BaseModel):
    id: uuid.UUID
    name: str
    code: str
    status: str
    country: str
    property_type: str | None
    room_count: int | None
    address: dict[str, Any]
    phone: str | None
    email: str | None
    website: str | None


class AdminRoomType(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    capacity: int
    max_adults: int | None
    max_children: int
    listed: bool


class CaseEvent(BaseModel):
    action: str
    actor: str | None
    actor_kind: str
    from_status: str | None
    to_status: str | None
    note: str | None
    at: datetime


class CaseDetail(BaseModel):
    case: AdminCaseFacts
    score: int
    checks: list[AdminCheck]
    hotel: AdminHotelFacts
    business: BusinessOut
    listing: ListingOut
    requirements: list[RequirementOut]
    documents: list[AdminDocument]
    room_types: list[AdminRoomType]
    images: list[ImageOut]
    events: list[CaseEvent]


class CheckIn(StrictModel):
    status: CheckStatus
    note: Note | None = None


class DocumentReview(StrictModel):
    decision: Literal["accepted", "rejected"]
    note: Note | None = None
    expires_on: date | None = None


class ReasonIn(StrictModel):
    reason: Reason


class OptionalNote(StrictModel):
    note: Annotated[str, StringConstraints(max_length=2000)] | None = None
    reverify_on: date | None = None


class ReverifyIn(StrictModel):
    on: date


class ModerateIn(StrictModel):
    action: Literal["suspend", "restore"]
    reason: Annotated[str, StringConstraints(max_length=1000)] | None = None


class CaseMove(BaseModel):
    status: str
    reverify_on: date | None = None


class CheckOut(BaseModel):
    code: str
    status: str


class IdNumberOut(BaseModel):
    id_number: str | None


# --- Markets (D102) ------------------------------------------------------------------------

MarketStatus = Literal["closed", "listing", "live"]
MarketItem = Literal[
    "data_protection",
    "data_location",
    "legal_documents",
    "consumer_law",
    "tax_rules",
    "payment_route",
    "legal_review",
]


class MarketCheckOut(BaseModel):
    item: str
    label: str
    done: bool
    note: str | None
    checked_by: str | None
    checked_at: datetime | None


class RequirementAdminOut(BaseModel):
    id: uuid.UUID
    property_type: str | None
    kind: str
    required: bool
    label: str
    help: str | None
    sort: int
    draft: bool


class MarketOut(BaseModel):
    country: str
    name: str
    currency: str
    data_region: str
    marketplace_status: MarketStatus
    status_changed_at: datetime | None
    notes: str | None
    checklist: list[MarketCheckOut]
    requirements: list[RequirementAdminOut]
    requirements_confirmed: bool
    live_blockers: list[str]
    version: int


class MarketRow(BaseModel):
    country: str
    name: str
    marketplace_status: MarketStatus
    checks_done: int
    checks_total: int
    status_changed_at: datetime


class MarketList(BaseModel):
    data: list[MarketRow]


class MarketStatusIn(StrictModel):
    status: MarketStatus
    reason: Reason


class MarketCheckIn(StrictModel):
    done: bool
    note: Annotated[str, StringConstraints(max_length=2000)] | None = None


class RequirementIn(StrictModel):
    kind: DocKind
    required: bool
    label: Text160
    help: Annotated[str, StringConstraints(max_length=400)] | None = None
    property_type: Annotated[str, StringConstraints(min_length=2, max_length=40)] | None = None
    sort: Annotated[int, Field(ge=0, le=1000)] | None = None
