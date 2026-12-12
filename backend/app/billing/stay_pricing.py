"""The accommodation pricing engine (E2, D103). Pure functions on integer minor units: no
database, no floats, no clock. The same inputs always give the same quote, and the quote is
what a booking freezes as its price snapshot (`ENGINE` names the rules used).

Per night:  rate = the highest-priority rate period covering that night and weekday (a period
            for this room type wins over a hotel-wide one at the same priority), else the room
            type's base rate. A period sets an absolute rate or adjusts the base rate by basis
            points (e.g. +2500 = 25 % more), rounded half up.
            + extra adults above the included occupancy x the extra-adult charge
            + children above what the included occupancy still covers x the extra-child charge
Accommodation VAT follows the hotel: rates include VAT, or VAT is added on top; not registered
means no VAT. Country charges (levies, city taxes) are added after: a percentage of the
accommodation amount excluding VAT, or a fixed amount per night, per person per night or per
stay; VAT is added to a charge only when the charge says so.
Restrictions are resolved apart from rates: every period covering the arrival night counts
(the longest minimum stay, the shortest maximum stay, any closure to arrival) and every period
covering the departure date (closure to departure), so a restriction-only period never hides a
rate.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any

from app.billing.vat import div_half_up, gross_and_vat, vat_included, vat_on_top

ENGINE = "stay-pricing/1"
ALL_DAYS = 0b1111111  # Monday = bit 0 ... Sunday = bit 6


@dataclass(frozen=True)
class RatePeriod:
    name: str
    starts_on: date
    ends_on: date  # inclusive: the last night it covers
    room_type_id: str | None = None  # None: every room type
    weekdays: int = ALL_DAYS
    rate_minor: int | None = None
    adjust_bp: int | None = None
    priority: int = 0
    min_stay: int | None = None
    max_stay: int | None = None
    closed_to_arrival: bool = False
    closed_to_departure: bool = False

    def covers(self, night: date, room_type_id: str) -> bool:
        return (
            self.starts_on <= night <= self.ends_on
            and bool(self.weekdays & (1 << night.weekday()))
            and (self.room_type_id is None or self.room_type_id == room_type_id)
        )


@dataclass(frozen=True)
class CountryCharge:
    code: str
    name: str
    kind: str  # percent | per_night | per_person_night | per_stay
    rate_bp: int | None = None
    amount_minor: int | None = None
    vat_applies: bool = False
    collected_for: str | None = None


@dataclass(frozen=True)
class RoomTypeRates:
    id: str
    name: str
    base_rate_minor: int
    base_occupancy: int
    extra_adult_minor: int
    extra_child_minor: int
    max_adults: int
    max_children: int
    capacity: int


@dataclass(frozen=True)
class Tax:
    rate_bp: int
    includes_vat: bool
    registered: bool
    label: str = "VAT"


@dataclass
class Quote:
    currency: str
    nights: list[dict[str, Any]] = field(default_factory=list)
    accommodation_minor: int = 0  # what the guest pays for the room itself, VAT included
    accommodation_vat_minor: int = 0
    charges: list[dict[str, Any]] = field(default_factory=list)
    total_minor: int = 0
    vat_minor: int = 0
    problems: list[dict[str, str]] = field(default_factory=list)

    def snapshot(self) -> dict[str, Any]:
        return {
            "engine": ENGINE,
            "currency": self.currency,
            "nights": self.nights,
            "accommodation_minor": self.accommodation_minor,
            "accommodation_vat_minor": self.accommodation_vat_minor,
            "charges": self.charges,
            "vat_minor": self.vat_minor,
            "total_minor": self.total_minor,
        }


def stay_nights(arrival: date, departure: date) -> list[date]:
    return [arrival + timedelta(days=i) for i in range((departure - arrival).days)]


def period_for(periods: list[RatePeriod], night: date, room_type_id: str) -> RatePeriod | None:
    """The period that prices this night: only periods that set or adjust a rate compete.
    Highest priority first; at equal priority a room-type period beats a hotel-wide one, and
    the shorter (more specific) period beats the longer one."""
    covering = [
        p
        for p in periods
        if p.covers(night, room_type_id) and (p.rate_minor is not None or p.adjust_bp is not None)
    ]
    if not covering:
        return None
    return max(
        covering,
        key=lambda p: (p.priority, p.room_type_id is not None, -(p.ends_on - p.starts_on).days),
    )


@dataclass(frozen=True)
class Restrictions:
    min_stay: int | None = None
    max_stay: int | None = None
    closed_to_arrival: bool = False
    closed_to_departure: bool = False


def restrictions_for(periods: list[RatePeriod], night: date, room_type_id: str) -> Restrictions:
    """Every period covering the night counts, and the strictest rule wins: the longest
    minimum stay, the shortest maximum stay, any closure to arrival or departure."""
    covering = [p for p in periods if p.covers(night, room_type_id)]
    mins = [p.min_stay for p in covering if p.min_stay]
    maxs = [p.max_stay for p in covering if p.max_stay]
    return Restrictions(
        min_stay=max(mins) if mins else None,
        max_stay=min(maxs) if maxs else None,
        closed_to_arrival=any(p.closed_to_arrival for p in covering),
        closed_to_departure=any(p.closed_to_departure for p in covering),
    )


def night_rate(base_minor: int, period: RatePeriod | None) -> int:
    if period is None:
        return base_minor
    if period.rate_minor is not None:
        return period.rate_minor
    if period.adjust_bp is not None:
        return max(0, div_half_up(base_minor * (10000 + period.adjust_bp), 10000))
    return base_minor


def quote_stay(
    *,
    room_type: RoomTypeRates,
    arrival: date,
    departure: date,
    adults: int,
    children: int,
    periods: list[RatePeriod],
    tax: Tax,
    charges: list[CountryCharge],
    currency: str,
) -> Quote:
    q = Quote(currency=currency)
    if departure <= arrival:
        q.problems.append({"code": "dates", "message": "Check-out must be after check-in."})
        return q
    if adults < 1:
        q.problems.append({"code": "adults", "message": "At least one adult must stay."})
    if adults > room_type.max_adults:
        q.problems.append(
            {"code": "adults", "message": f"This room sleeps at most {room_type.max_adults} adults."}
        )
    if children > room_type.max_children:
        q.problems.append(
            {"code": "children", "message": f"This room takes at most {room_type.max_children} children."}
        )
    if adults + children > room_type.capacity:
        q.problems.append(
            {"code": "capacity", "message": f"This room sleeps at most {room_type.capacity} people."}
        )

    nights = stay_nights(arrival, departure)
    first = restrictions_for(periods, arrival, room_type.id)
    last = restrictions_for(periods, departure, room_type.id)
    if first.min_stay and len(nights) < first.min_stay:
        q.problems.append(
            {"code": "min_stay", "message": f"Stays from this date are at least {first.min_stay} nights."}
        )
    if first.max_stay and len(nights) > first.max_stay:
        q.problems.append(
            {"code": "max_stay", "message": f"Stays from this date are at most {first.max_stay} nights."}
        )
    if first.closed_to_arrival:
        q.problems.append({"code": "closed_to_arrival", "message": "Arrivals are not possible on this date."})
    if last.closed_to_departure:
        q.problems.append(
            {"code": "closed_to_departure", "message": "Departures are not possible on this date."}
        )

    extra_adults = max(0, adults - room_type.base_occupancy)
    extra_children = max(0, children - max(0, room_type.base_occupancy - adults))
    net_accommodation = 0  # excluding VAT, the base for percentage charges
    for night in nights:
        period = period_for(periods, night, room_type.id)
        rate = night_rate(room_type.base_rate_minor, period)
        extra = extra_adults * room_type.extra_adult_minor + extra_children * room_type.extra_child_minor
        gross, vat = gross_and_vat(
            rate + extra, tax.rate_bp, includes_vat=tax.includes_vat, registered=tax.registered
        )
        q.nights.append(
            {
                "date": night.isoformat(),
                "rate_minor": rate,
                "extra_guests_minor": extra,
                "gross_minor": gross,
                "vat_minor": vat,
                "period": period.name if period else None,
            }
        )
        q.accommodation_minor += gross
        q.accommodation_vat_minor += vat
        net_accommodation += gross - vat

    people = adults + children
    for c in charges:
        if c.kind == "percent":
            amount = div_half_up(net_accommodation * (c.rate_bp or 0), 10000)
        elif c.kind == "per_night":
            amount = (c.amount_minor or 0) * len(nights)
        elif c.kind == "per_person_night":
            amount = (c.amount_minor or 0) * len(nights) * people
        else:  # per_stay
            amount = c.amount_minor or 0
        vat = vat_on_top(amount, tax.rate_bp) if (c.vat_applies and tax.registered) else 0
        q.charges.append(
            {
                "code": c.code,
                "name": c.name,
                "kind": c.kind,
                "amount_minor": amount + vat,
                "vat_minor": vat,
                "collected_for": c.collected_for,
            }
        )
    q.vat_minor = q.accommodation_vat_minor + sum(int(c["vat_minor"]) for c in q.charges)
    q.total_minor = q.accommodation_minor + sum(int(c["amount_minor"]) for c in q.charges)
    return q


__all__ = [
    "ENGINE",
    "CountryCharge",
    "Quote",
    "RatePeriod",
    "RoomTypeRates",
    "Tax",
    "night_rate",
    "quote_stay",
    "stay_nights",
    "vat_included",
]
