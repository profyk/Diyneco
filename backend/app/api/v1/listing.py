"""/listing: a property's marketplace listing and verification (hotel side), and
/admin/verification: Diyneco's verification desk (D99)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request, Response

from app.api.deps import IdemUser, Principal, StepUp, Uow, require_permission, state_of
from app.schemas.listings import (
    BusinessIn,
    BusinessOut,
    CaseDetail,
    CaseMove,
    CaseOut,
    CaseStatus,
    CheckCode,
    CheckIn,
    CheckOut,
    DocumentList,
    DocumentOut,
    DocumentReview,
    DocumentStart,
    DocumentUpload,
    DownloadOut,
    IdNumberOut,
    ImageList,
    ImageOut,
    ImagePatch,
    ImageStart,
    ImageUpload,
    ListingIn,
    ListingOut,
    ListingOverview,
    ModerateIn,
    OptionalNote,
    PublishIn,
    QueueList,
    ReasonIn,
    ReverifyIn,
)
from app.services import listings as svc
from app.services import verification as desk

router = APIRouter(prefix="/listing", tags=["listing"])
admin_router = APIRouter(prefix="/admin/verification", tags=["admin-verification"])

ListingManage = Annotated[Principal, Depends(require_permission("listing.manage"))]
VerificationRead = Annotated[Principal, Depends(require_permission("platform.verification.read"))]
VerificationDecide = Annotated[Principal, Depends(require_permission("platform.verification.decide"))]
ListingsModerate = Annotated[Principal, Depends(require_permission("platform.listings.moderate"))]


# --- Hotel side ----------------------------------------------------------------------------


@router.get("", response_model=ListingOverview)
async def overview(request: Request, uow: Uow, principal: ListingManage) -> dict[str, Any]:
    """Everything the Listing screen shows: business, listing, documents asked for, what is
    still missing, the verification case and whether the property is live."""
    return await svc.overview(state_of(request), uow, principal.tenant(request))


@router.put("/business", response_model=BusinessOut)
async def put_business(
    body: BusinessIn, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    return await svc.put_business(state_of(request), uow, principal.tenant(request), body.model_dump())


@router.put("/profile", response_model=ListingOut)
async def put_profile(
    body: ListingIn, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    return await svc.put_listing(uow, principal.tenant(request), body.model_dump())


@router.post("/publish", response_model=ListingOut)
async def publish(body: PublishIn, request: Request, uow: Uow, principal: ListingManage) -> dict[str, Any]:
    return await svc.set_published(uow, principal.tenant(request), body.published)


@router.get("/documents", response_model=DocumentList)
async def documents(
    request: Request, uow: Uow, principal: ListingManage, history: Annotated[bool, Query()] = False
) -> dict[str, Any]:
    return {"data": await svc.list_documents(uow, principal.tenant(request), history=history)}


@router.post("/documents", status_code=201, response_model=DocumentUpload)
async def start_document(
    body: DocumentStart, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    """Returns a signed upload URL; PUT the file there, then call `confirm`."""
    return await svc.start_document(state_of(request), uow, principal.tenant(request), body.model_dump())


@router.post("/documents/{document_id}/confirm", response_model=DocumentOut)
async def confirm_document(
    document_id: uuid.UUID, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    return await svc.confirm_document(state_of(request), uow, principal.tenant(request), document_id)


@router.get("/documents/{document_id}/download", response_model=DownloadOut)
async def download_document(
    document_id: uuid.UUID, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    return {"url": await svc.document_url(state_of(request), uow, principal.tenant(request), document_id)}


@router.get("/images", response_model=ImageList)
async def images(request: Request, uow: Uow, principal: ListingManage) -> dict[str, Any]:
    return {"data": await svc.list_images(state_of(request), uow, principal.tenant(request))}


@router.post("/images", status_code=201, response_model=ImageUpload)
async def start_image(
    body: ImageStart, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    return await svc.start_image(state_of(request), uow, principal.tenant(request), body.model_dump())


@router.put("/images/{image_id}", response_model=ImageOut)
async def update_image(
    image_id: uuid.UUID, body: ImagePatch, request: Request, uow: Uow, principal: ListingManage
) -> dict[str, Any]:
    return await svc.update_image(
        uow, principal.tenant(request), image_id, body.model_dump(exclude_unset=True)
    )


@router.delete("/images/{image_id}", status_code=204)
async def delete_image(image_id: uuid.UUID, request: Request, uow: Uow, principal: ListingManage) -> Response:
    await svc.delete_image(state_of(request), uow, principal.tenant(request), image_id)
    return Response(status_code=204)


@router.post("/verification/submit", response_model=CaseOut)
async def submit(idem: IdemUser, request: Request, uow: Uow, principal: ListingManage) -> Response:
    result = await svc.submit(state_of(request), uow, principal.tenant(request))
    response: Response = await idem.complete(uow, 200, CaseOut.model_validate(result).model_dump(mode="json"))
    return response


# --- Platform side -------------------------------------------------------------------------


async def _done(idem: Any, uow: Uow, result: dict[str, Any], model: Any = CaseMove) -> Response:
    response: Response = await idem.complete(uow, 200, model.model_validate(result).model_dump(mode="json"))
    return response


@admin_router.get("", response_model=QueueList)
async def queue(
    uow: Uow, principal: VerificationRead, status: Annotated[CaseStatus | None, Query()] = None
) -> dict[str, Any]:
    return {"data": await desk.queue(uow, status)}


@admin_router.get("/{hotel_id}/cases/{case_id}", response_model=CaseDetail)
async def case_detail(
    hotel_id: uuid.UUID, case_id: uuid.UUID, request: Request, uow: Uow, principal: VerificationRead
) -> dict[str, Any]:
    return await desk.detail(state_of(request), uow, principal.for_hotel(request, hotel_id), case_id)


@admin_router.get("/{hotel_id}/documents/{document_id}/download", response_model=DownloadOut)
async def admin_download(
    hotel_id: uuid.UUID, document_id: uuid.UUID, request: Request, uow: Uow, principal: VerificationRead
) -> dict[str, Any]:
    ctx = principal.for_hotel(request, hotel_id)
    return {"url": await desk.document_url(state_of(request), uow, ctx, document_id)}


@admin_router.post("/{hotel_id}/id-number", response_model=IdNumberOut)
async def reveal_id_number(
    hotel_id: uuid.UUID, request: Request, uow: Uow, principal: VerificationDecide, _s: StepUp
) -> dict[str, Any]:
    """The representative's ID number in clear, for checking against the ID document."""
    ctx = principal.for_hotel(request, hotel_id)
    return {"id_number": await desk.reveal_id_number(state_of(request), uow, ctx)}


@admin_router.post("/{hotel_id}/cases/{case_id}/start", response_model=CaseMove)
async def start_review(
    idem: IdemUser,
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> Response:
    return await _done(
        idem, uow, await desk.start_review(uow, principal.for_hotel(request, hotel_id), case_id)
    )


@admin_router.put("/{hotel_id}/cases/{case_id}/checks/{code}", response_model=CheckOut)
async def set_check(
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    code: CheckCode,
    body: CheckIn,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> dict[str, Any]:
    return await desk.set_check(
        uow, principal.for_hotel(request, hotel_id), case_id, code, body.status, body.note
    )


@admin_router.post("/{hotel_id}/documents/{document_id}/review", response_model=DocumentOut)
async def review_document(
    hotel_id: uuid.UUID,
    document_id: uuid.UUID,
    body: DocumentReview,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> dict[str, Any]:
    ctx = principal.for_hotel(request, hotel_id)
    return await desk.review_document(uow, ctx, document_id, body.decision, body.note, body.expires_on)


@admin_router.post("/{hotel_id}/cases/{case_id}/request-info", response_model=CaseMove)
async def request_info(
    idem: IdemUser,
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> Response:
    ctx = principal.for_hotel(request, hotel_id)
    return await _done(idem, uow, await desk.request_info(state_of(request), uow, ctx, case_id, body.reason))


@admin_router.post("/{hotel_id}/cases/{case_id}/approve", response_model=CaseMove)
async def approve(
    idem: IdemUser,
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    body: OptionalNote,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> Response:
    ctx = principal.for_hotel(request, hotel_id)
    result = await desk.approve(state_of(request), uow, ctx, case_id, body.note, body.reverify_on)
    return await _done(idem, uow, result)


@admin_router.post("/{hotel_id}/cases/{case_id}/reject", response_model=CaseMove)
async def reject(
    idem: IdemUser,
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> Response:
    ctx = principal.for_hotel(request, hotel_id)
    return await _done(idem, uow, await desk.reject(state_of(request), uow, ctx, case_id, body.reason))


@admin_router.post("/{hotel_id}/cases/{case_id}/suspend", response_model=CaseMove)
async def suspend(
    idem: IdemUser,
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> Response:
    ctx = principal.for_hotel(request, hotel_id)
    return await _done(idem, uow, await desk.suspend(state_of(request), uow, ctx, case_id, body.reason))


@admin_router.post("/{hotel_id}/cases/{case_id}/reopen", response_model=CaseMove)
async def reopen(
    idem: IdemUser,
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    body: ReasonIn,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> Response:
    return await _done(
        idem, uow, await desk.reopen(uow, principal.for_hotel(request, hotel_id), case_id, body.reason)
    )


@admin_router.post("/{hotel_id}/cases/{case_id}/reverify", response_model=CaseMove)
async def reverify(
    hotel_id: uuid.UUID,
    case_id: uuid.UUID,
    body: ReverifyIn,
    request: Request,
    uow: Uow,
    principal: VerificationDecide,
    _s: StepUp,
) -> dict[str, Any]:
    return await desk.schedule_reverification(uow, principal.for_hotel(request, hotel_id), case_id, body.on)


@admin_router.post("/{hotel_id}/listing/moderation", response_model=ListingOut)
async def moderate(
    hotel_id: uuid.UUID, body: ModerateIn, request: Request, uow: Uow, principal: ListingsModerate, _s: StepUp
) -> dict[str, Any]:
    ctx = principal.for_hotel(request, hotel_id)
    return await desk.moderate_listing(state_of(request), uow, ctx, body.action, body.reason)
