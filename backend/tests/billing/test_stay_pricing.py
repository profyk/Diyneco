"""The accommodation pricing engine (D103): exact to the cent, deterministic, every rule."""

from __future__ import annotations

from datetime import date

from app.billing.stay_pricing import CountryCharge, RatePeriod, RoomTypeRates, Tax, quote_stay

ROOM = RoomTypeRates(
    id="rt",
    name="Double",
    base_rate_minor=100000,
    base_occupancy=2,
    extra_adult_minor=20000,
    extra_child_minor=10000,
    max_adults=3,
    max_children=2,
    capacity=4,
)
VAT_IN = Tax(rate_bp=1500, includes_vat=True, registered=True)
VAT_OUT = Tax(rate_bp=1500, includes_vat=False, registered=True)
NO_VAT = Tax(rate_bp=1500, includes_vat=True, registered=False)
FRI, SUN, MON = date(2027, 1, 1), date(2027, 1, 3), date(2027, 1, 4)  # 1 Jan 2027 is a Friday
WEEKEND = 0b1100000  # Saturday and Sunday nights


def q(**kw):
    args = {
        "room_type": ROOM,
        "arrival": FRI,
        "departure": MON,
        "adults": 2,
        "children": 0,
        "periods": [],
        "tax": VAT_IN,
        "charges": [],
        "currency": "ZAR",
    }
    args.update(kw)
    return quote_stay(**args)


def test_base_rate_vat_inclusive():
    r = q()
    assert [n["rate_minor"] for n in r.nights] == [100000] * 3
    assert r.accommodation_minor == 300000 and r.total_minor == 300000
    assert r.accommodation_vat_minor == 3 * 13043  # 100000 * 15/115 = 13043.48 -> 13043
    assert not r.problems


def test_vat_on_top_and_not_registered():
    assert q(tax=VAT_OUT).total_minor == 3 * 115000
    unreg = q(tax=NO_VAT)
    assert unreg.total_minor == 300000 and unreg.vat_minor == 0


def test_weekend_and_season_and_priority():
    weekend = RatePeriod(
        name="Weekend",
        starts_on=date(2026, 1, 1),
        ends_on=date(2027, 12, 31),
        weekdays=WEEKEND,
        adjust_bp=2500,
    )
    season = RatePeriod(
        name="Festive", starts_on=date(2026, 12, 15), ends_on=date(2027, 1, 2), rate_minor=180000, priority=1
    )
    r = q(periods=[weekend, season])
    # Fri: festive (priority 1). Sat 2 Jan: festive still beats weekend. Sun 3 Jan: weekend +25 %.
    assert [(n["rate_minor"], n["period"]) for n in r.nights] == [
        (180000, "Festive"),
        (180000, "Festive"),
        (125000, "Weekend"),
    ]


def test_room_type_period_beats_hotel_wide_at_same_priority():
    wide = RatePeriod(name="Hotel", starts_on=FRI, ends_on=SUN, rate_minor=90000)
    own = RatePeriod(name="Double only", starts_on=FRI, ends_on=SUN, rate_minor=95000, room_type_id="rt")
    other = RatePeriod(
        name="Other room", starts_on=FRI, ends_on=SUN, rate_minor=1, room_type_id="x", priority=9
    )
    assert {n["period"] for n in q(periods=[wide, own, other]).nights} == {"Double only"}


def test_extra_guests():
    r = q(adults=3, children=1)
    # 1 extra adult (R200) + 1 child beyond the included 2 (R100) per night.
    assert r.nights[0]["extra_guests_minor"] == 30000 and r.total_minor == 3 * 130000
    # One adult and one child fit within the included occupancy of 2.
    assert q(adults=1, children=1).nights[0]["extra_guests_minor"] == 0


def test_restrictions_and_occupancy_problems():
    p = RatePeriod(name="Long", starts_on=FRI, ends_on=FRI, min_stay=4, closed_to_arrival=True)
    codes = {x["code"] for x in q(periods=[p]).problems}
    assert codes == {"min_stay", "closed_to_arrival"}
    ctd = RatePeriod(name="No Monday out", starts_on=MON, ends_on=MON, closed_to_departure=True)
    assert {x["code"] for x in q(periods=[ctd]).problems} == {"closed_to_departure"}
    assert {x["code"] for x in q(adults=4, children=2).problems} == {"adults", "capacity"}
    assert {x["code"] for x in q(adults=0).problems} == {"adults"}
    assert {x["code"] for x in q(arrival=MON, departure=FRI).problems} == {"dates"}


def test_country_charges():
    levy = CountryCharge(code="zw_tourism_levy", name="Tourism levy", kind="percent", rate_bp=200)
    city = CountryCharge(
        code="city", name="City tax", kind="per_person_night", amount_minor=500, vat_applies=True
    )
    r = q(charges=[levy, city], children=1)
    net = 3 * (110000 - 14348)  # gross 1100.00 contains VAT 143.48
    assert r.charges[0]["amount_minor"] == round(net * 0.02)
    # City tax: R5 x 3 nights x 3 people = R45, plus 15 % VAT = R51.75.
    assert r.charges[1]["amount_minor"] == 5175 and r.charges[1]["vat_minor"] == 675
    assert r.total_minor == r.accommodation_minor + r.charges[0]["amount_minor"] + 5175


def test_snapshot_is_complete_and_names_the_engine():
    s = q().snapshot()
    assert s["engine"] == "stay-pricing/1" and s["currency"] == "ZAR" and len(s["nights"]) == 3


def test_a_restriction_only_period_never_hides_a_rate():
    """Regression: a shorter minimum-stay period used to win the night and drop the season's rate."""
    season = RatePeriod(name="Peak", starts_on=FRI, ends_on=SUN, rate_minor=200000)
    rule = RatePeriod(name="Two nights", starts_on=FRI, ends_on=FRI, min_stay=2)
    longer = RatePeriod(name="Festive rule", starts_on=FRI, ends_on=SUN, min_stay=3, max_stay=10)
    r = q(periods=[season, rule, longer])
    assert [n["rate_minor"] for n in r.nights] == [200000] * 3
    assert r.problems == []  # 3 nights meets the strictest minimum (3)
    short = q(periods=[season, rule, longer], departure=SUN)
    assert [x["code"] for x in short.problems] == ["min_stay"]
