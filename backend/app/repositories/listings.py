"""One hotel's business profile, verification documents and cases, listing and photos (D99).
Every query filters by the context's hotel_id; RLS enforces the same rule underneath."""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import TenantContext
from app.models.listings import (
    BusinessProfile,
    ListingProfile,
    PropertyDocument,
    PropertyImage,
    VerificationCase,
    VerificationCheck,
    VerificationEvent,
    VerificationRequirement,
)

CHECK_CODES = (
    "business_identity",
    "property_existence",
    "operating_authority",
    "address",
    "contact",
    "legal_documents",
    "bank_account",
    "listing_content",
    "physical_inspection",
)
OPEN_STATUSES = ("draft", "submitted", "under_review", "more_info_required", "approved", "suspended")


class ListingRepository:
    def __init__(self, session: AsyncSession, ctx: TenantContext) -> None:
        self.s = session
        self.ctx = ctx
        self.h = ctx.hotel_id

    # --- Business profile -------------------------------------------------------------------

    async def business(self, *, for_update: bool = False) -> BusinessProfile | None:
        q = (
            select(BusinessProfile)
            .where(BusinessProfile.hotel_id == self.h)
            .execution_options(populate_existing=True)
        )
        if for_update:
            q = q.with_for_update()
        return (await self.s.execute(q)).scalar_one_or_none()

    async def upsert_business(self, values: dict[str, Any]) -> BusinessProfile:
        stmt = pg_insert(BusinessProfile).values(hotel_id=self.h, **values)
        if values:
            stmt = stmt.on_conflict_do_update(
                index_elements=[BusinessProfile.hotel_id],
                set_={**values, "version": BusinessProfile.version + 1},
            )
        else:
            stmt = stmt.on_conflict_do_nothing()
        await self.s.execute(stmt)
        found = await self.business()
        if found is None:  # pragma: no cover - just written in this transaction
            raise RuntimeError("row not found after upsert")
        return found

    # --- Listing profile --------------------------------------------------------------------

    async def listing(self, *, for_update: bool = False) -> ListingProfile | None:
        q = select(ListingProfile).where(ListingProfile.hotel_id == self.h)
        if for_update:
            q = q.with_for_update()
        return (await self.s.execute(q)).scalar_one_or_none()

    async def ensure_listing(self) -> ListingProfile:
        await self.s.execute(pg_insert(ListingProfile).values(hotel_id=self.h).on_conflict_do_nothing())
        found = await self.listing(for_update=True)
        if found is None:  # pragma: no cover - just written in this transaction
            raise RuntimeError("row not found after upsert")
        return found

    async def update_listing(
        self, expected_version: int | None, values: dict[str, Any]
    ) -> ListingProfile | None:
        q = update(ListingProfile).where(ListingProfile.hotel_id == self.h)
        if expected_version is not None:
            q = q.where(ListingProfile.version == expected_version)
        return (
            await self.s.execute(
                q.values(**values, version=ListingProfile.version + 1).returning(ListingProfile)
            )
        ).scalar_one_or_none()

    # --- Documents --------------------------------------------------------------------------

    async def requirements(self, country: str, property_type: str | None) -> list[VerificationRequirement]:
        rows = (
            await self.s.execute(
                select(VerificationRequirement)
                .where(
                    VerificationRequirement.country == country,
                    (VerificationRequirement.property_type.is_(None))
                    | (VerificationRequirement.property_type == property_type),
                )
                .order_by(VerificationRequirement.sort, VerificationRequirement.kind)
            )
        ).scalars()
        # A property-type row replaces the country-wide row of the same kind.
        by_kind: dict[str, VerificationRequirement] = {}
        for r in rows:
            if r.kind not in by_kind or r.property_type is not None:
                by_kind[r.kind] = r
        return sorted(by_kind.values(), key=lambda r: (r.sort, r.kind))

    async def documents(self, *, current_only: bool = True) -> list[PropertyDocument]:
        q = select(PropertyDocument).where(PropertyDocument.hotel_id == self.h)
        if current_only:
            q = q.where(PropertyDocument.replaced_by.is_(None), PropertyDocument.state != "refused")
        return list((await self.s.execute(q.order_by(PropertyDocument.created_at))).scalars())

    async def document(self, doc_id: uuid.UUID, *, for_update: bool = False) -> PropertyDocument | None:
        q = select(PropertyDocument).where(PropertyDocument.hotel_id == self.h, PropertyDocument.id == doc_id)
        if for_update:
            q = q.with_for_update()
        return (await self.s.execute(q)).scalar_one_or_none()

    async def add_document(self, values: dict[str, Any]) -> PropertyDocument:
        return (
            await self.s.execute(
                insert(PropertyDocument).values(hotel_id=self.h, **values).returning(PropertyDocument)
            )
        ).scalar_one()

    async def update_document(self, doc_id: uuid.UUID, values: dict[str, Any]) -> PropertyDocument:
        return (
            await self.s.execute(
                update(PropertyDocument)
                .where(PropertyDocument.hotel_id == self.h, PropertyDocument.id == doc_id)
                .values(**values)
                .returning(PropertyDocument)
            )
        ).scalar_one()

    async def replace_current(self, kind: str, new_id: uuid.UUID) -> None:
        await self.s.execute(
            update(PropertyDocument)
            .where(
                PropertyDocument.hotel_id == self.h,
                PropertyDocument.kind == kind,
                PropertyDocument.replaced_by.is_(None),
                PropertyDocument.id != new_id,
                PropertyDocument.state == "uploaded",
            )
            .values(replaced_by=new_id)
        )

    # --- Cases ------------------------------------------------------------------------------

    async def open_case(self, *, for_update: bool = False) -> VerificationCase | None:
        q = select(VerificationCase).where(
            VerificationCase.hotel_id == self.h, VerificationCase.status.in_(OPEN_STATUSES)
        )
        if for_update:
            q = q.with_for_update()
        return (await self.s.execute(q)).scalar_one_or_none()

    async def latest_case(self) -> VerificationCase | None:
        return (
            await self.s.execute(
                select(VerificationCase)
                .where(VerificationCase.hotel_id == self.h)
                .order_by(VerificationCase.created_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()

    async def case(self, case_id: uuid.UUID, *, for_update: bool = False) -> VerificationCase | None:
        q = select(VerificationCase).where(
            VerificationCase.hotel_id == self.h, VerificationCase.id == case_id
        )
        if for_update:
            q = q.with_for_update()
        return (await self.s.execute(q)).scalar_one_or_none()

    async def create_case(self) -> VerificationCase:
        case = (
            await self.s.execute(insert(VerificationCase).values(hotel_id=self.h).returning(VerificationCase))
        ).scalar_one()
        await self.s.execute(
            insert(VerificationCheck),
            [{"case_id": case.id, "hotel_id": self.h, "code": c} for c in CHECK_CODES],
        )
        return case

    async def update_case(self, case_id: uuid.UUID, values: dict[str, Any]) -> VerificationCase:
        return (
            await self.s.execute(
                update(VerificationCase)
                .where(VerificationCase.hotel_id == self.h, VerificationCase.id == case_id)
                .values(**values, version=VerificationCase.version + 1)
                .returning(VerificationCase)
            )
        ).scalar_one()

    async def checks(self, case_id: uuid.UUID) -> list[VerificationCheck]:
        rows = (
            await self.s.execute(
                select(VerificationCheck).where(
                    VerificationCheck.hotel_id == self.h, VerificationCheck.case_id == case_id
                )
            )
        ).scalars()
        order = {c: i for i, c in enumerate(CHECK_CODES)}
        return sorted(rows, key=lambda c: order.get(c.code, 99))

    async def set_check(
        self, case_id: uuid.UUID, code: str, values: dict[str, Any]
    ) -> VerificationCheck | None:
        return (
            await self.s.execute(
                update(VerificationCheck)
                .where(
                    VerificationCheck.hotel_id == self.h,
                    VerificationCheck.case_id == case_id,
                    VerificationCheck.code == code,
                )
                .values(**values)
                .returning(VerificationCheck)
            )
        ).scalar_one_or_none()

    async def reset_checks(self, case_id: uuid.UUID) -> None:
        await self.s.execute(
            update(VerificationCheck)
            .where(VerificationCheck.hotel_id == self.h, VerificationCheck.case_id == case_id)
            .values(status="pending", note=None, checked_by=None, checked_at=None)
        )

    async def add_event(self, case_id: uuid.UUID, values: dict[str, Any]) -> None:
        await self.s.execute(insert(VerificationEvent).values(hotel_id=self.h, case_id=case_id, **values))

    async def events(self, case_id: uuid.UUID) -> list[VerificationEvent]:
        return list(
            (
                await self.s.execute(
                    select(VerificationEvent)
                    .where(VerificationEvent.hotel_id == self.h, VerificationEvent.case_id == case_id)
                    .order_by(VerificationEvent.created_at, VerificationEvent.id)
                )
            ).scalars()
        )

    # --- Images -----------------------------------------------------------------------------

    async def images(self) -> list[PropertyImage]:
        return list(
            (
                await self.s.execute(
                    select(PropertyImage)
                    .where(PropertyImage.hotel_id == self.h)
                    .order_by(
                        PropertyImage.room_type_id.nulls_first(), PropertyImage.sort, PropertyImage.created_at
                    )
                )
            ).scalars()
        )

    async def image(self, image_id: uuid.UUID) -> PropertyImage | None:
        return (
            await self.s.execute(
                select(PropertyImage).where(PropertyImage.hotel_id == self.h, PropertyImage.id == image_id)
            )
        ).scalar_one_or_none()

    async def image_count(self) -> int:
        return int(
            (await self.s.execute(select(func.count()).where(PropertyImage.hotel_id == self.h))).scalar_one()
        )

    async def add_image(self, values: dict[str, Any]) -> PropertyImage:
        return (
            await self.s.execute(
                insert(PropertyImage).values(hotel_id=self.h, **values).returning(PropertyImage)
            )
        ).scalar_one()

    async def update_image(self, image_id: uuid.UUID, values: dict[str, Any]) -> PropertyImage | None:
        return (
            await self.s.execute(
                update(PropertyImage)
                .where(PropertyImage.hotel_id == self.h, PropertyImage.id == image_id)
                .values(**values)
                .returning(PropertyImage)
            )
        ).scalar_one_or_none()

    async def delete_image(self, image_id: uuid.UUID) -> None:
        await self.s.execute(
            delete(PropertyImage).where(PropertyImage.hotel_id == self.h, PropertyImage.id == image_id)
        )
