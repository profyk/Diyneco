"""/marketplace (public), /customer/auth and /customer (travellers) (E3, D106).

Public endpoints need no account and are rate limited per address. Traveller endpoints take a
`customer` access token, which no staff or admin endpoint accepts (and the reverse)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import select, text

from app.api.deps import IdemAnon, Uow, _limit, bearer_token, client_ip, state_of
from app.core.errors import AppError
from app.models.customers import Customer, CustomerSession
from app.schemas.marketplace import (
    Accepted,
    CustomerLogin,
    CustomerOut,
    CustomerPatch,
    CustomerRefresh,
    CustomerRegister,
    CustomerReset,
    CustomerTokens,
    DestinationList,
    EmailCode,
    EmailOnly,
    FavouriteList,
    MarketplaceBookingIn,
    PropertyPage,
    SearchOut,
    SuggestOut,
    TravellerBooking,
    TravellerBookingList,
)
from app.services import customers as svc
from app.services import marketplace as mp

public_router = APIRouter(prefix="/marketplace", tags=["marketplace"])
auth_router = APIRouter(prefix="/customer/auth", tags=["customer-auth"])
customer_router = APIRouter(prefix="/customer", tags=["customer"])

COOKIE = "__Host-diyneco_crt"
PUBLIC_CACHE = "public, max-age=60, stale-while-revalidate=300"


async def limit_public(request: Request) -> None:
    await _limit(request, "marketplace_ip", client_ip(request) or "unknown")


async def limit_customer_auth(request: Request) -> None:
    await _limit(request, "customer_auth_ip", client_ip(request) or "unknown")


@dataclass(frozen=True)
class Traveller:
    id: uuid.UUID
    session_id: uuid.UUID
    customer: Customer


async def get_traveller(request: Request, uow: Uow) -> Traveller:
    st = state_of(request)
    claims = st.jwt.verify(bearer_token(request), "access")
    if claims.get("kind") != "customer":
        raise AppError("UNAUTHENTICATED")
    try:
        cid, sid = uuid.UUID(str(claims["sub"])), uuid.UUID(str(claims["sid"]))
    except (KeyError, ValueError) as exc:
        raise AppError("UNAUTHENTICATED") from exc
    s = uow.session
    live = (
        await s.execute(
            select(CustomerSession.id).where(
                CustomerSession.id == sid,
                CustomerSession.customer_id == cid,
                CustomerSession.revoked_at.is_(None),
                CustomerSession.expires_at > text("now()"),
            )
        )
    ).first()
    c = (await s.execute(select(Customer).where(Customer.id == cid))).scalar_one_or_none()
    if live is None or c is None or c.status != "active":
        raise AppError("UNAUTHENTICATED")
    await _limit(request, "customer", str(cid))
    return Traveller(cid, sid, c)


Me = Annotated[Traveller, Depends(get_traveller)]
Public = [Depends(limit_public)]
AuthLimited = [Depends(limit_customer_auth)]


def _client(request: Request) -> svc.Client:
    return svc.Client(ip=client_ip(request), user_agent=request.headers.get("user-agent"))


def _web(request: Request) -> bool:
    origin = request.headers.get("origin")
    return bool(origin and origin in state_of(request).settings.cors_allowed_origins)


def _tokens(request: Request, t: svc.Tokens) -> JSONResponse:
    web = _web(request)
    body = CustomerTokens(
        access_token=t.access_token,
        expires_in=t.expires_in,
        refresh_token=None if web else t.refresh_token,
        customer=CustomerOut.model_validate(svc.payload(t.customer)),
    ).model_dump(mode="json")
    response = JSONResponse(body)
    if web:
        response.set_cookie(
            COOKIE,
            t.refresh_token,
            max_age=int(svc.REFRESH_TTL.total_seconds()),
            path="/",
            secure=True,
            httponly=True,
            samesite="strict",
        )
    return response


# --- Public --------------------------------------------------------------------------------


@public_router.get("/search", response_model=SearchOut, dependencies=Public)
async def search(
    request: Request,
    uow: Uow,
    response: Response,
    q: Annotated[str | None, Query(max_length=80)] = None,
    country: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None,
    region: Annotated[str | None, Query(max_length=80)] = None,
    city: Annotated[str | None, Query(max_length=80)] = None,
    types: Annotated[list[str] | None, Query(max_length=20)] = None,
    amenities: Annotated[list[str] | None, Query(max_length=20)] = None,
    arrival: date | None = None,
    departure: date | None = None,
    adults: Annotated[int | None, Query(ge=1, le=20)] = None,
    children: Annotated[int | None, Query(ge=0, le=20)] = None,
    lat: Annotated[float | None, Query(ge=-90, le=90)] = None,
    lng: Annotated[float | None, Query(ge=-180, le=180)] = None,
    radius_km: Annotated[float | None, Query(gt=0, le=500)] = None,
    currency: Annotated[str | None, Query(pattern=r"^[A-Z]{3}$")] = None,
    price_min: Annotated[int | None, Query(ge=0)] = None,
    price_max: Annotated[int | None, Query(ge=0)] = None,
    children_allowed: bool | None = None,
    pets_allowed: bool | None = None,
    sort: Literal["recommended", "price_asc", "price_desc", "distance"] | None = None,
    page: Annotated[int, Query(ge=1, le=100)] = 1,
) -> dict[str, Any]:
    """Verified properties in live markets. Filters: text, country, region, city, property
    types, amenities, guests, price per night (within one currency), near a point (the point is
    used for this search only). With dates, only properties with a bookable room are returned,
    each with its real total for the stay."""
    if (arrival is None) != (departure is None) or (arrival and departure and departure <= arrival):
        raise AppError("VALIDATION_FAILED", "Give both dates, check-out after check-in.")
    if (lat is None) != (lng is None):
        raise AppError("VALIDATION_FAILED", "Give both latitude and longitude.")
    if arrival is None:
        response.headers["Cache-Control"] = PUBLIC_CACHE
    filters = {k: v for k, v in locals().items() if k not in ("request", "uow", "response")}
    return await mp.search(state_of(request), uow, filters)


@public_router.get("/suggest", response_model=SuggestOut, dependencies=Public)
async def suggest(
    uow: Uow, response: Response, q: Annotated[str, Query(min_length=1, max_length=80)]
) -> dict[str, Any]:
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return await mp.suggest(uow, q)


@public_router.get("/destinations", response_model=DestinationList, dependencies=Public)
async def destinations(
    uow: Uow, response: Response, country: Annotated[str | None, Query(pattern=r"^[A-Z]{2}$")] = None
) -> dict[str, Any]:
    response.headers["Cache-Control"] = PUBLIC_CACHE
    return {"data": await mp.destinations(uow, country)}


@public_router.get("/properties/{slug}", response_model=PropertyPage, dependencies=Public)
async def property_page(
    slug: str,
    request: Request,
    uow: Uow,
    arrival: date | None = None,
    departure: date | None = None,
    adults: Annotated[int | None, Query(ge=1, le=20)] = None,
    children: Annotated[int | None, Query(ge=0, le=20)] = None,
) -> dict[str, Any]:
    if (arrival is None) != (departure is None) or (arrival and departure and departure <= arrival):
        raise AppError("VALIDATION_FAILED", "Give both dates, check-out after check-in.")
    f = {"arrival": arrival, "departure": departure, "adults": adults, "children": children}
    return await mp.property_page(state_of(request), uow, slug, f)


@public_router.get("/images/{image_id}/{width}.webp")
async def image(image_id: uuid.UUID, width: int, request: Request, uow: Uow) -> Response:
    data = await mp.image_bytes(state_of(request), uow, image_id, width)
    return Response(
        content=data,
        media_type="image/webp",
        headers={"Cache-Control": "public, max-age=86400", "Cross-Origin-Resource-Policy": "cross-origin"},
    )


# --- Traveller sign-in ---------------------------------------------------------------------


@auth_router.post("/register", status_code=202, response_model=Accepted, dependencies=AuthLimited)
async def register(body: CustomerRegister, request: Request, uow: Uow) -> dict[str, Any]:
    """Always 202, whether or not the address has an account; a code is emailed."""
    await svc.register(state_of(request), uow, body.model_dump())
    return {"status": "accepted"}


@auth_router.post("/resend", status_code=202, response_model=Accepted, dependencies=AuthLimited)
async def resend(body: EmailOnly, request: Request, uow: Uow) -> dict[str, Any]:
    await svc.resend(state_of(request), uow, body.email)
    return {"status": "accepted"}


@auth_router.post("/verify", response_model=CustomerTokens, dependencies=AuthLimited)
async def verify(body: EmailCode, request: Request, uow: Uow) -> JSONResponse:
    return _tokens(request, await svc.verify(state_of(request), uow, body.email, body.code, _client(request)))


@auth_router.post("/login", response_model=CustomerTokens, dependencies=AuthLimited)
async def login(body: CustomerLogin, request: Request, uow: Uow) -> JSONResponse:
    return _tokens(
        request, await svc.login(state_of(request), uow, body.email, body.password, _client(request))
    )


@auth_router.post("/refresh", response_model=CustomerTokens)
async def refresh(body: CustomerRefresh, request: Request, uow: Uow) -> JSONResponse:
    token = body.refresh_token or request.cookies.get(COOKIE)
    if not token:
        raise AppError("UNAUTHENTICATED")
    return _tokens(request, await svc.refresh(state_of(request), uow, token, _client(request)))


@auth_router.post("/logout", status_code=204)
async def logout(uow: Uow, me: Me) -> Response:
    await svc.logout(uow, me.session_id)
    response = Response(status_code=204)
    response.delete_cookie(COOKIE, path="/", secure=True, httponly=True, samesite="strict")
    return response


@auth_router.post("/forgot", status_code=202, response_model=Accepted, dependencies=AuthLimited)
async def forgot(body: EmailOnly, request: Request, uow: Uow) -> dict[str, Any]:
    await svc.forgot(state_of(request), uow, body.email)
    return {"status": "accepted"}


@auth_router.post("/reset", status_code=204, dependencies=AuthLimited)
async def reset(body: CustomerReset, request: Request, uow: Uow) -> Response:
    await svc.reset(state_of(request), uow, body.email, body.code, body.password)
    return Response(status_code=204)


# --- Traveller account ---------------------------------------------------------------------


@customer_router.get("/me", response_model=CustomerOut)
async def me(me: Me) -> dict[str, Any]:
    return svc.payload(me.customer)


@customer_router.patch("/me", response_model=CustomerOut)
async def patch_me(body: CustomerPatch, uow: Uow, me: Me) -> dict[str, Any]:
    return await svc.update_profile(uow, me.id, body.model_dump(exclude_unset=True))


@customer_router.delete("/me", status_code=204)
async def delete_me(uow: Uow, me: Me) -> Response:
    """Deletes the account's personal details (POPIA); bookings keep what the property must."""
    await svc.delete_account(uow, me.id)
    return Response(status_code=204)


@customer_router.get("/favourites", response_model=FavouriteList)
async def favourites(uow: Uow, me: Me) -> dict[str, Any]:
    return {"data": await svc.favourites(uow, me.id)}


@customer_router.put("/favourites/{property_id}", status_code=204)
async def add_favourite(property_id: uuid.UUID, uow: Uow, me: Me) -> Response:
    await svc.set_favourite(uow, me.id, property_id, True)
    return Response(status_code=204)


@customer_router.delete("/favourites/{property_id}", status_code=204)
async def remove_favourite(property_id: uuid.UUID, uow: Uow, me: Me) -> Response:
    await svc.set_favourite(uow, me.id, property_id, False)
    return Response(status_code=204)


@customer_router.get("/bookings", response_model=TravellerBookingList)
async def my_bookings(uow: Uow, me: Me) -> dict[str, Any]:
    return {"data": await mp.my_bookings(uow, me.id)}


@customer_router.get("/bookings/{reference}", response_model=TravellerBooking)
async def my_booking(reference: str, uow: Uow, me: Me) -> dict[str, Any]:
    return await mp.my_booking(uow, me.id, reference)


@customer_router.post("/bookings", status_code=201, response_model=TravellerBooking)
async def book(idem: IdemAnon, body: MarketplaceBookingIn, request: Request, uow: Uow, me: Me) -> Response:
    """Books at the price the traveller saw (`expected_total_minor`), after accepting the policy."""
    if not body.accept_policy:
        raise AppError("VALIDATION_FAILED", "Accept the cancellation policy to book.")
    result = await mp.book(state_of(request), uow, me.id, me.customer, body.model_dump())
    response: Response = await idem.complete(
        uow, 201, TravellerBooking.model_validate(result).model_dump(mode="json")
    )
    return response


@customer_router.post("/bookings/{reference}/cancel", response_model=TravellerBooking)
async def cancel(reference: str, uow: Uow, me: Me) -> dict[str, Any]:
    return await mp.cancel_mine(uow, me.id, reference)
