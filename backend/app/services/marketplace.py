"""The public marketplace (E3, D106): search, suggestions, destinations, property pages, photos,
and travellers' bookings.

Only the public projection `listing_properties` is searched, and only properties in markets
that are **live** appear (D102): verified, published, unmoderated properties of active hotels
(D99). When dates are given, each candidate's real availability and price come from its own
tenant: the request switches `app.hotel_id` per property (RLS stays in force) and asks the same
pricing engine the booking will use, so a price shown is the price booked.

Distances use the haversine formula in SQL on the projection's latitude and longitude; the
traveller's position is used for that one query and never stored.
"""

from __future__ import annotations

import math
import uuid
from datetime import date
from typing import Any

from sqlalchemy import and_, func, literal, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.countries import COUNTRIES
from app.core.errors import AppError
from app.core.state import AppState
from app.db.session import TenantContext, UnitOfWork, set_tenant
from app.models.listings import ListingProperty, Market
from app.models.rates import Booking
from app.payments import registry
from app.services import booking_payments, bookings, commission, inventory
from app.services.rooms import money

PAGE_SIZE = 20
MAX_PRICED = 60  # candidates priced per dated search, nearest or best first
EARTH_KM = 6371.0


def _live_join() -> Any:
    return and_(Market.country == ListingProperty.country, Market.marketplace_status == "live")


def _distance_km(lat: float, lng: float) -> Any:
    """Haversine distance from (lat, lng) to the property, in km (SQL expression)."""
    rlat, rlng = math.radians(lat), math.radians(lng)
    plat = func.radians(ListingProperty.latitude)
    plng = func.radians(ListingProperty.longitude)
    a = func.power(func.sin((plat - rlat) / 2), 2) + func.cos(rlat) * func.cos(plat) * func.power(
        func.sin((plng - rlng) / 2), 2
    )
    return 2 * EARTH_KM * func.asin(func.least(1.0, func.sqrt(a)))


def image_url(base: str, image_id: str, width: int = 480) -> str:
    return f"{base}/api/v1/marketplace/images/{image_id}/{width}.webp"


def _card(st: AppState, p: ListingProperty, distance: float | None) -> dict[str, Any]:
    base = st.settings.api_base_url.rstrip("/")
    images = [i for i in p.images if "480" in (i.get("widths") or {})]
    max_guests = max((int(rt.get("capacity") or 0) for rt in p.room_types), default=0)
    return {
        "id": p.property_id,
        "slug": p.slug,
        "name": p.name,
        "property_type": p.property_type,
        "country": p.country,
        "country_name": COUNTRIES[p.country].name if p.country in COUNTRIES else p.country,
        "region": p.region,
        "city": p.city,
        "suburb": p.suburb,
        "headline": p.headline,
        "latitude": p.latitude,
        "longitude": p.longitude,
        "amenities": list(p.amenities)[:12],
        "from_price": money(p.from_price_minor, p.currency) if p.from_price_minor is not None else None,
        "image": image_url(base, images[0]["id"]) if images else None,
        "image_count": len(images),
        "verified": True,
        "inspected": p.inspected,
        "max_guests": max_guests,
        "distance_km": round(distance, 1) if distance is not None else None,
        "rating": p.rating_x10 / 10 if p.rating_x10 else None,
        "review_count": p.review_count,
        "stay": None,
    }


def _filtered(q: Any, f: dict[str, Any], dist: Any, near: bool) -> Any:
    if f.get("q"):
        term = f["q"].strip().lower()
        q = q.where(
            or_(
                ListingProperty.search_text.ilike(f"%{term}%"),
                func.lower(ListingProperty.name).ilike(f"%{term}%"),
                func.similarity(ListingProperty.search_text, term) > 0.25,
            )
        )
    if f.get("country"):
        q = q.where(ListingProperty.country == f["country"])
    if f.get("region"):
        q = q.where(func.lower(ListingProperty.region) == f["region"].strip().lower())
    if f.get("city"):
        q = q.where(func.lower(ListingProperty.city) == f["city"].strip().lower())
    if f.get("types"):
        q = q.where(ListingProperty.property_type.in_(f["types"]))
    if f.get("amenities"):
        q = q.where(ListingProperty.amenities.contains([a.lower() for a in f["amenities"]]))
    if f.get("currency") and (f.get("price_min") is not None or f.get("price_max") is not None):
        # Prices are compared only within one currency: never converted silently.
        q = q.where(ListingProperty.currency == f["currency"])
        if f.get("price_min") is not None:
            q = q.where(ListingProperty.from_price_minor >= f["price_min"])
        if f.get("price_max") is not None:
            q = q.where(ListingProperty.from_price_minor <= f["price_max"])
    if near:
        q = q.where(ListingProperty.latitude.is_not(None))
        if f.get("radius_km"):
            q = q.where(dist <= float(f["radius_km"]))
    if f.get("children_allowed"):
        q = q.where(ListingProperty.children_allowed.is_(True))
    if f.get("min_rating"):
        q = q.where(ListingProperty.rating_x10 >= int(float(f["min_rating"]) * 10))
    if f.get("pets_allowed"):
        q = q.where(ListingProperty.pets_allowed.is_(True))

    return q


def _ordered(q: Any, sort: str, dist: Any, near: bool) -> Any:
    if sort == "distance" and near:
        q = q.order_by(dist, ListingProperty.name)
    elif sort == "price_asc":
        q = q.order_by(ListingProperty.from_price_minor.asc().nulls_last(), ListingProperty.name)
    elif sort == "price_desc":
        q = q.order_by(ListingProperty.from_price_minor.desc().nulls_last(), ListingProperty.name)
    elif sort == "rating":
        q = q.order_by(ListingProperty.rating_x10.desc().nulls_last(), ListingProperty.review_count.desc())
    else:  # recommended: inspected, then photo-rich, then newest verified
        q = q.order_by(
            ListingProperty.inspected.desc(),
            func.jsonb_array_length(ListingProperty.images).desc(),
            ListingProperty.verified_at.desc(),
        )
    return q


async def search(st: AppState, uow: UnitOfWork, f: dict[str, Any]) -> dict[str, Any]:
    s = uow.session
    near = f.get("lat") is not None and f.get("lng") is not None
    dist = _distance_km(float(f["lat"]), float(f["lng"])) if near else literal(None)
    q = select(ListingProperty, dist.label("distance")).join(Market, _live_join())
    q = _filtered(q, f, dist, near)
    sort = f.get("sort") or ("distance" if near else "recommended")
    q = _ordered(q, sort, dist, near)

    rows = (await s.execute(q.limit(500))).all()
    sponsored = set(await commission.featured(uow, date.today()))
    guests = int(f.get("adults") or 1) + int(f.get("children") or 0)
    cards = [_card(st, p, d) for p, d in rows if not f.get("adults") or _fits(p, guests)]
    for c in cards:
        c["sponsored"] = c["id"] in sponsored
    facets = _facets(cards)

    arrival, departure = f.get("arrival"), f.get("departure")
    if arrival and departure:
        priced = []
        for card in cards[:MAX_PRICED]:
            stay = await _best_stay(
                s, card["id"], arrival, departure, int(f.get("adults") or 2), int(f.get("children") or 0)
            )
            if stay is not None:
                card["stay"] = stay
                priced.append(card)
        cards = priced
        if sort == "price_asc":
            cards.sort(key=lambda c: c["stay"]["total"]["amount_minor"])
        elif sort == "price_desc":
            cards.sort(key=lambda c: -c["stay"]["total"]["amount_minor"])
    page = max(1, int(f.get("page") or 1))
    start = (page - 1) * PAGE_SIZE
    return {
        "data": cards[start : start + PAGE_SIZE],
        "total": len(cards),
        "page": page,
        "page_size": PAGE_SIZE,
        "facets": facets,
        "sort": sort,
    }


def _fits(p: ListingProperty, guests: int) -> bool:
    return any(int(rt.get("capacity") or 0) >= guests for rt in p.room_types)


def _facets(cards: list[dict[str, Any]]) -> dict[str, Any]:
    types: dict[str, int] = {}
    countries: dict[str, int] = {}
    cities: dict[str, int] = {}
    for c in cards:
        if c["property_type"]:
            types[c["property_type"]] = types.get(c["property_type"], 0) + 1
        countries[c["country"]] = countries.get(c["country"], 0) + 1
        if c["city"]:
            cities[c["city"]] = cities.get(c["city"], 0) + 1
    return {
        "property_types": [{"value": k, "count": v} for k, v in sorted(types.items(), key=lambda x: -x[1])],
        "countries": [
            {"value": k, "name": COUNTRIES[k].name if k in COUNTRIES else k, "count": v}
            for k, v in sorted(countries.items(), key=lambda x: -x[1])
        ],
        "cities": [{"value": k, "count": v} for k, v in sorted(cities.items(), key=lambda x: -x[1])[:20]],
    }


async def _best_stay(
    s: AsyncSession, property_id: uuid.UUID, arrival: date, departure: date, adults: int, children: int
) -> dict[str, Any] | None:
    """The cheapest bookable room type for these dates, priced in the property's own tenant."""
    ctx = TenantContext(hotel_id=property_id, actor_type="system", actor_id=None, actor_label="marketplace")
    await set_tenant(s, property_id)
    try:
        listed = await _listed_room_types(s, property_id)
        best = None
        for rt_id in listed:
            q, tightest, rt = await inventory.quote(s, ctx, rt_id, arrival, departure, adults, children)
            pay = inventory.quote_payload(q, tightest, rt)
            if pay["bookable"] and (best is None or q.total_minor < best["total"]["amount_minor"]):
                best = {
                    "room_type_id": rt.id,
                    "room_type": rt.name,
                    "nights": len(q.nights),
                    "total": money(q.total_minor, q.currency),
                    "available": pay["available"],
                }
        return best
    finally:
        await set_tenant(s, None)


async def _listed_room_types(s: AsyncSession, property_id: uuid.UUID) -> list[uuid.UUID]:
    p = (
        await s.execute(select(ListingProperty.room_types).where(ListingProperty.property_id == property_id))
    ).scalar_one_or_none()
    return [uuid.UUID(rt["id"]) for rt in (p or [])]


async def suggest(uow: UnitOfWork, term: str) -> dict[str, Any]:
    """Places and properties for the search box, from live markets only."""
    s = uow.session
    t = term.strip().lower()
    if len(t) < 2:
        return {"places": [], "properties": []}
    base = select(ListingProperty).join(Market, _live_join())
    places_q = (
        select(ListingProperty.city, ListingProperty.region, ListingProperty.country, func.count())
        .join(Market, _live_join())
        .where(ListingProperty.city.is_not(None), func.lower(ListingProperty.city).startswith(t))
        .group_by(ListingProperty.city, ListingProperty.region, ListingProperty.country)
        .order_by(func.count().desc())
        .limit(6)
    )
    regions_q = (
        select(ListingProperty.region, ListingProperty.country, func.count())
        .join(Market, _live_join())
        .where(ListingProperty.region.is_not(None), func.lower(ListingProperty.region).startswith(t))
        .group_by(ListingProperty.region, ListingProperty.country)
        .limit(3)
    )
    countries = [
        {"kind": "country", "country": c.code, "label": c.name}
        for c in COUNTRIES.values()
        if c.name.lower().startswith(t)
    ][:3]
    live = set((await s.execute(select(Market.country).where(Market.marketplace_status == "live"))).scalars())
    places = (
        [
            {
                "kind": "city",
                "city": r[0],
                "region": r[1],
                "country": r[2],
                "label": f"{r[0]}, {r[1] or r[2]}",
                "count": r[3],
            }
            for r in (await s.execute(places_q)).all()
        ]
        + [
            {"kind": "region", "region": r[0], "country": r[1], "label": r[0], "count": r[2]}
            for r in (await s.execute(regions_q)).all()
        ]
        + [c for c in countries if c["country"] in live]
    )
    props = (
        await s.execute(
            base.where(func.lower(ListingProperty.name).contains(t)).order_by(ListingProperty.name).limit(5)
        )
    ).scalars()
    return {
        "places": places,
        "properties": [{"slug": p.slug, "name": p.name, "city": p.city, "country": p.country} for p in props],
    }


async def destinations(uow: UnitOfWork, country: str | None) -> list[dict[str, Any]]:
    """Countries, regions and cities with how many properties each has (for destination pages)."""
    q = (
        select(
            ListingProperty.country,
            ListingProperty.region,
            ListingProperty.city,
            func.count(),
            func.min(ListingProperty.from_price_minor),
            func.min(ListingProperty.currency),
        )
        .join(Market, _live_join())
        .group_by(ListingProperty.country, ListingProperty.region, ListingProperty.city)
        .order_by(func.count().desc())
    )
    if country:
        q = q.where(ListingProperty.country == country)
    return [
        {
            "country": r[0],
            "country_name": COUNTRIES[r[0]].name if r[0] in COUNTRIES else r[0],
            "region": r[1],
            "city": r[2],
            "count": r[3],
            "from_price": money(r[4], r[5]) if r[4] is not None else None,
        }
        for r in (await uow.session.execute(q)).all()
    ]


async def _live_property(s: AsyncSession, slug: str) -> ListingProperty:
    p = (
        await s.execute(
            select(ListingProperty).join(Market, _live_join()).where(ListingProperty.slug == slug)
        )
    ).scalar_one_or_none()
    if p is None:
        raise AppError("NOT_FOUND")
    return p


async def property_page(st: AppState, uow: UnitOfWork, slug: str, f: dict[str, Any]) -> dict[str, Any]:
    s = uow.session
    p = await _live_property(s, slug)
    base = st.settings.api_base_url.rstrip("/")
    card = _card(st, p, None)
    rooms = []
    ctx = TenantContext(hotel_id=p.property_id, actor_type="system", actor_id=None, actor_label="marketplace")
    await set_tenant(s, p.property_id)
    try:
        policy = await bookings._default_policy(s, ctx)
        policy_out = bookings.policy_payload(policy)
        for rt in p.room_types:
            entry: dict[str, Any] = {
                "id": rt["id"],
                "name": rt["name"],
                "description": rt.get("description"),
                "capacity": rt.get("capacity"),
                "max_adults": rt.get("max_adults"),
                "max_children": rt.get("max_children"),
                "beds": rt.get("beds") or [],
                "size_m2": rt.get("size_m2"),
                "amenities": rt.get("amenities") or [],
                "from_price": money(int(rt["base_rate_minor"]), p.currency),
                "images": [
                    image_url(base, i["id"], 1200)
                    for i in p.images
                    if i.get("room_type_id") == rt["id"] and "1200" in (i.get("widths") or {})
                ],
                "quote": None,
            }
            if f.get("arrival") and f.get("departure"):
                q, tightest, rtm = await inventory.quote(
                    s,
                    ctx,
                    uuid.UUID(rt["id"]),
                    f["arrival"],
                    f["departure"],
                    int(f.get("adults") or 2),
                    int(f.get("children") or 0),
                )
                entry["quote"] = inventory.quote_payload(q, tightest, rtm)
            rooms.append(entry)
    finally:
        await set_tenant(s, None)
    return {
        **card,
        "description": p.description,
        "address_line": p.address_line,
        "amenities": list(p.amenities),
        "check_in_from": p.check_in_from,
        "check_out_until": p.check_out_until,
        "house_rules": p.house_rules,
        "children_allowed": p.children_allowed,
        "pets_allowed": p.pets_allowed,
        "smoking_allowed": p.smoking_allowed,
        "images": [
            {
                "url": image_url(base, i["id"], 1200),
                "thumb": image_url(base, i["id"], 480),
                "caption": i.get("caption"),
                "area": i.get("area"),
            }
            for i in p.images
            if "1200" in (i.get("widths") or {})
        ],
        "room_types": rooms,
        "policy": policy_out["description"],
        "supplier": {
            "legal_name": p.legal_name or p.name,
            "registration_number": p.registration_number,
            "phone": p.phone,
            "email": p.email,
            "address": ", ".join(x for x in (p.address_line, p.city, p.region) if x),
        },
        "verified_at": p.verified_at,
    }


async def image_bytes(st: AppState, uow: UnitOfWork, image_id: uuid.UUID, width: int) -> bytes:
    if width not in (160, 480, 1200):
        raise AppError("NOT_FOUND")
    row = (
        await uow.session.execute(
            select(ListingProperty.images)
            .join(Market, _live_join())
            .where(ListingProperty.images.contains([{"id": str(image_id)}]))
        )
    ).scalar_one_or_none()
    if row is None:
        raise AppError("NOT_FOUND")
    image = next(i for i in row if i.get("id") == str(image_id))
    key = (image.get("widths") or {}).get(str(width))
    if not key:
        raise AppError("NOT_FOUND")
    return await st.storage.get(st.settings.storage_bucket_assets, key)


# --- Travellers' bookings ------------------------------------------------------------------


async def book(
    st: AppState, uow: UnitOfWork, customer_id: uuid.UUID, customer: Any, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    p = await _live_property(s, body["slug"])
    online = body.get("payment") == "online"
    ctx = TenantContext(
        hotel_id=p.property_id, actor_type="system", actor_id=None, actor_label=f"traveller:{customer_id}"
    )
    await set_tenant(s, p.property_id)
    if online and not (await _payment_options(st, s, ctx, p.currency))["available"]:
        raise AppError(
            "INVALID_TRANSITION", "This property takes payment on arrival. Choose to pay at the property."
        )
    result = await bookings.create(
        st,
        uow,
        ctx,
        {
            "room_type_id": body["room_type_id"],
            "arrival": body["arrival"],
            "departure": body["departure"],
            "adults": body["adults"],
            "children": body.get("children") or 0,
            "guest_name": body.get("guest_name") or customer.name,
            "guest_email": customer.email,
            "guest_phone": body.get("guest_phone") or customer.phone,
            "special_requests": body.get("special_requests"),
            "expected_total_minor": body["expected_total_minor"],
            "payment_mode": "online" if online else "pay_at_property",
            "hold": online,
        },
        channel="marketplace",
        customer_id=customer_id,
        actor_kind="customer",
    )
    view = _traveller_view(result, p)
    if online:
        b = (
            await s.execute(
                select(Booking).where(Booking.hotel_id == p.property_id, Booking.id == result["id"])
            )
        ).scalar_one()
        site = (st.settings.marketplace_url or "http://localhost:3007").rstrip("/")
        pay = await booking_payments.start(st, s, ctx, b, f"{site}/book/pay?ref={b.reference}")
        view["checkout_url"] = pay["checkout_url"]
        view["test_mode"] = pay["test_mode"]
    return view


async def _payment_options(
    st: AppState, s: AsyncSession, ctx: TenantContext, currency: str
) -> dict[str, Any]:
    c = await booking_payments.account(st, s, ctx, currency)
    if c is not None:
        plugin = registry.get(c.provider)
        return {
            "available": True,
            "provider": plugin.label,
            "methods": [m.label for m in plugin.methods if m.key in c.methods],
            "test_mode": c.test_mode,
        }
    test = booking_payments.sandbox_allowed(st)
    return {
        "available": test,
        "provider": "Test payments" if test else None,
        "methods": [],
        "test_mode": test,
    }


async def payment_options(st: AppState, uow: UnitOfWork, slug: str) -> dict[str, Any]:
    p = await _live_property(uow.session, slug)
    ctx = TenantContext(hotel_id=p.property_id, actor_type="system", actor_id=None, actor_label="marketplace")
    await set_tenant(uow.session, p.property_id)
    out = await _payment_options(st, uow.session, ctx, p.currency)
    await set_tenant(uow.session, None)
    return out


async def check_payment(
    st: AppState, uow: UnitOfWork, customer_id: uuid.UUID, reference: str
) -> dict[str, Any]:
    """The traveller is back from the provider's page: ask the provider, then show the booking."""
    ctx, booking_id = await _in_my_booking(uow.session, customer_id, reference)
    attempt = await booking_payments.open_attempt(uow.session, ctx, booking_id)
    result = await booking_payments.refresh(st, uow, ctx, attempt) if attempt else None
    await set_tenant(uow.session, None)
    return {**await my_booking(uow, customer_id, reference), "payment_result": result}


def _traveller_view(b: dict[str, Any], p: ListingProperty | None) -> dict[str, Any]:
    return {
        "reference": b["reference"],
        "status": b["status"],
        "property": {"slug": p.slug, "name": p.name, "city": p.city, "country": p.country} if p else None,
        "room_type": b["room_type"]["name"],
        "arrival_date": b["arrival_date"],
        "departure_date": b["departure_date"],
        "nights": b["nights"],
        "adults": b["adults"],
        "children": b["children"],
        "total": b["total"],
        "payment_mode": b["payment_mode"],
        "policy": b["policy"].get("description"),
        "cancellation_fee": b["cancellation_fee"],
        "cancelled_at": b["cancelled_at"],
        "created_at": b["created_at"],
        "paid": b.get("paid"),
        "refunded": b.get("refunded"),
    }


async def _property_of(s: AsyncSession, hotel_id: uuid.UUID) -> ListingProperty | None:
    return (
        await s.execute(select(ListingProperty).where(ListingProperty.property_id == hotel_id))
    ).scalar_one_or_none()


async def my_bookings(uow: UnitOfWork, customer_id: uuid.UUID) -> list[dict[str, Any]]:
    s = uow.session
    refs = (await s.execute(text("SELECT * FROM app.customer_booking_refs(:c)"), {"c": customer_id})).all()
    out = []
    for hotel_id, booking_id, _arrival in sorted(refs, key=lambda r: r[2], reverse=True):
        ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller")
        await set_tenant(s, hotel_id)
        b = (
            await s.execute(select(Booking).where(Booking.hotel_id == hotel_id, Booking.id == booking_id))
        ).scalar_one()
        payload = await bookings.payload_for(s, ctx, b)
        await set_tenant(s, None)
        out.append(_traveller_view(payload, await _property_of(s, hotel_id)))
    return out


async def _mine(s: AsyncSession, customer_id: uuid.UUID, reference: str) -> tuple[uuid.UUID, uuid.UUID]:
    row = (
        await s.execute(
            text("SELECT hotel_id, booking_id FROM app.customer_booking_by_reference(:c, :r)"),
            {"c": customer_id, "r": reference},
        )
    ).first()
    if row is None:
        raise AppError("NOT_FOUND")
    return row[0], row[1]


async def my_booking(uow: UnitOfWork, customer_id: uuid.UUID, reference: str) -> dict[str, Any]:
    s = uow.session
    hotel_id, booking_id = await _mine(s, customer_id, reference)
    ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller")
    await set_tenant(s, hotel_id)
    b = (
        await s.execute(select(Booking).where(Booking.hotel_id == hotel_id, Booking.id == booking_id))
    ).scalar_one()
    payload = await bookings.payload_for(s, ctx, b)
    await set_tenant(s, None)
    return _traveller_view(payload, await _property_of(s, hotel_id))


async def cancel_mine(uow: UnitOfWork, customer_id: uuid.UUID, reference: str) -> dict[str, Any]:
    """Travellers cancel for their own reasons; the fee follows the frozen policy. Death or
    hospitalisation is recorded by the property after seeing evidence (CPA s17)."""
    s = uow.session
    hotel_id, booking_id = await _mine(s, customer_id, reference)
    ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller")
    await set_tenant(s, hotel_id)
    result = await bookings.cancel(uow, ctx, booking_id, "guest_request", None, actor_kind="customer")
    await set_tenant(s, None)
    return _traveller_view(result, await _property_of(s, hotel_id))


async def _in_my_booking(
    s: AsyncSession, customer_id: uuid.UUID, reference: str
) -> tuple[TenantContext, uuid.UUID]:
    """Opens the tenant of one of the traveller's own bookings; anyone else's is not found."""
    hotel_id, booking_id = await _mine(s, customer_id, reference)
    await set_tenant(s, hotel_id)
    return (
        TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller"),
        booking_id,
    )


async def change_quote(
    uow: UnitOfWork, customer_id: uuid.UUID, reference: str, body: dict[str, Any]
) -> dict[str, Any]:
    ctx, booking_id = await _in_my_booking(uow.session, customer_id, reference)
    return await bookings.change_quote(uow, ctx, booking_id, body, actor_kind="customer")


async def change_mine(
    st: AppState, uow: UnitOfWork, customer_id: uuid.UUID, reference: str, body: dict[str, Any]
) -> dict[str, Any]:
    s = uow.session
    ctx, booking_id = await _in_my_booking(s, customer_id, reference)
    result = await bookings.change_dates(st, uow, ctx, booking_id, body, actor_kind="customer")
    await set_tenant(s, None)
    return _traveller_view(result, await _property_of(s, ctx.hotel_id))


async def my_confirmation(uow: UnitOfWork, customer_id: uuid.UUID, reference: str) -> tuple[str, bytes]:
    ctx, booking_id = await _in_my_booking(uow.session, customer_id, reference)
    return await bookings.confirmation_pdf(uow, ctx, booking_id)


async def featured_cards(st: AppState, uow: UnitOfWork) -> list[dict[str, Any]]:
    """Paid featured placements, always marked sponsored, only for live verified listings."""
    ids = await commission.featured(uow, date.today())
    if not ids:
        return []
    rows = (
        await uow.session.execute(
            select(ListingProperty).join(Market, _live_join()).where(ListingProperty.property_id.in_(ids))
        )
    ).scalars()
    return [{**_card(st, p, None), "sponsored": True} for p in rows]


async def sandbox_pay(
    st: AppState, uow: UnitOfWork, customer_id: uuid.UUID, reference: str, outcome: str
) -> dict[str, Any]:
    """Test mode only: the sandbox checkout's outcome, settled on the server (D111)."""
    s = uow.session
    hotel_id, booking_id = await _mine(s, customer_id, reference)
    ctx = TenantContext(hotel_id=hotel_id, actor_type="system", actor_id=None, actor_label="traveller")
    await set_tenant(s, hotel_id)
    b = (
        await s.execute(
            select(Booking).where(Booking.hotel_id == hotel_id, Booking.id == booking_id).with_for_update()
        )
    ).scalar_one()
    result = await booking_payments.settle(st, s, ctx, b, outcome)
    if result == "confirmed":
        await bookings.confirm(st, uow, ctx, booking_id, actor_kind="customer")
    elif result == "late_refunded" and b.status == "held":
        await bookings._expire(s, ctx, b)
    b = (
        await s.execute(select(Booking).where(Booking.hotel_id == hotel_id, Booking.id == booking_id))
    ).scalar_one()
    payload = await bookings.payload_for(s, ctx, b)
    await set_tenant(s, None)
    return {**_traveller_view(payload, await _property_of(s, hotel_id)), "payment_result": result}
