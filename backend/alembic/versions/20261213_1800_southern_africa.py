"""Southern Africa: every SADC country as a market, its draft documents and levies, and the
property categories a southern African marketplace needs (D105)

- Property categories gain safari_lodge, tented_camp, self_catering and farm_stay.
- markets + market_checks: all 16 SADC member states. South Africa stays at `listing`; the
  others start `closed` with their launch checklist, so nothing opens before the legal work.
- verification_requirements (drafts): the five documents every country needs, named for the
  local registry where confirmed, plus the tourism licence or registration where the research
  found a national requirement (docs/ecosystem/01-compliance-register.md section 14).
- country_charges (drafts, never applied until confirmed): Namibia 2 % levy (Namibia Tourism
  Board), Botswana P10 per paying guest per night (Tourism Industry Training Fund), Zambia
  1.5 % tourism levy, Mauritius EUR 3 tourist fee per tourist per night (in EUR, so the engine
  will not apply it to MUR prices until it is set in MUR). Rates found in public sources;
  confirm with local advisers before going live.

Revision ID: 0043
Revises: 0042
Create Date: 2026-12-13 18:00
"""

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

OLD = (
    "'hotel','boutique_hotel','resort','motel','inn','lodge','guest_house','bed_and_breakfast',"
    "'aparthotel','serviced_apartments','holiday_home','country_house','hostel','camp','other'"
)
NEW = (
    "'hotel','boutique_hotel','resort','motel','inn','lodge','safari_lodge','tented_camp','guest_house',"
    "'bed_and_breakfast','farm_stay','aparthotel','serviced_apartments','self_catering','holiday_home',"
    "'country_house','hostel','camp','other'"
)
SADC = ("AO", "BW", "CD", "KM", "LS", "MG", "MU", "MW", "MZ", "NA", "SC", "SZ", "TZ", "ZM", "ZW")
ITEMS = ("data_protection", "data_location", "legal_documents", "consumer_law", "tax_rules", "payment_route", "legal_review")

# (registration label, tourism licence label or None, tourism licence required)
LOCAL = {
    "NA": ("Company or close corporation registration (BIPA)", "Namibia Tourism Board registration certificate", True),
    "BW": ("Company registration (CIPA)", "Tourist Enterprise Licence (category A or B)", True),
    "ZM": ("Company registration (PACRA)", "Tourism and Hospitality Licence (Zambia Tourism Agency)", True),
    "MU": ("Business registration (CBRD)", "Tourism Enterprise Licence (Tourism Authority)", True),
    "TZ": ("Company or business name registration (BRELA)", "Tourism business licence", False),
}
GENERIC_REG = "Business or company registration certificate"
GENERIC_TOURISM = "Tourism licence or registration from the national tourism authority, where one is required"


def _q(s: str | None) -> str:
    return "NULL" if s is None else "'" + s.replace("'", "''") + "'"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        f"""
        ALTER TABLE app.hotels DROP CONSTRAINT hotels_property_type_check;
        ALTER TABLE app.hotels ADD CONSTRAINT hotels_property_type_check CHECK (property_type IN ({NEW}));
        """
    )
    for c in SADC:
        op.execute(
            f"INSERT INTO app.markets (country, marketplace_status, notes) VALUES ({_q(c)}, 'closed', "
            "'SADC market: prepare documents, levies and the launch checklist before opening.') ON CONFLICT DO NOTHING"
        )
        op.execute(
            "INSERT INTO app.market_checks (country, item) SELECT "
            f"{_q(c)}, unnest(ARRAY[{', '.join(_q(i) for i in ITEMS)}]) ON CONFLICT DO NOTHING"
        )
        if c == "ZW":
            continue  # seeded with E1 (D99)
        reg, tourism, tourism_required = LOCAL.get(c, (GENERIC_REG, GENERIC_TOURISM, False))
        rows = [
            ("business_registration", True, reg, None),
            ("representative_identity", True, "National ID or passport of the person who represents the property", None),
            ("proof_of_authority", True, "Proof that this person may act for the business", None),
            ("proof_of_address", True, "Proof of the property's physical address", None),
            ("bank_confirmation", True, "Bank confirmation letter for the account that receives payouts", None),
            ("accommodation_licence", tourism_required, tourism, None),
            ("tax_registration", False, "Tax or VAT registration certificate", None),
        ]
        op.execute(
            "INSERT INTO app.verification_requirements (country, kind, required, label, help, sort) VALUES "
            + ", ".join(
                f"({_q(c)}, {_q(k)}, {str(r).lower()}, {_q(label)}, {_q(h)}, {i})"
                for i, (k, r, label, h) in enumerate(rows)
            )
            + " ON CONFLICT DO NOTHING"
        )
    op.execute(
        """
        INSERT INTO app.country_charges (country, code, name, kind, rate_bp, amount_minor, currency, collected_for, starts_on)
        VALUES
          ('NA', 'na_tourism_levy', 'Tourism levy', 'percent', 200, NULL, NULL, 'Namibia Tourism Board', '2004-11-01'),
          ('BW', 'bw_training_levy', 'Tourism training levy', 'per_person_night', NULL, 1000, 'BWP',
             'Tourism Industry Training Fund', '2013-01-01'),
          ('ZM', 'zm_tourism_levy', 'Tourism levy', 'percent', 150, NULL, NULL, 'Zambia Revenue Authority', '2016-07-22'),
          ('MU', 'mu_tourist_fee', 'Tourist fee', 'per_person_night', NULL, 300, 'EUR',
             'Mauritius Revenue Authority', '2025-10-01');
        """
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    codes = ", ".join(_q(c) for c in SADC if c != "ZW")
    op.execute(
        f"""
        DELETE FROM app.country_charges WHERE code IN ('na_tourism_levy','bw_training_levy','zm_tourism_levy','mu_tourist_fee');
        DELETE FROM app.verification_requirements WHERE country IN ({codes});
        DELETE FROM app.market_checks WHERE country IN ({", ".join(_q(c) for c in SADC)});
        DELETE FROM app.markets WHERE country IN ({", ".join(_q(c) for c in SADC)});
        UPDATE app.hotels SET property_type = 'other' WHERE property_type NOT IN ({OLD});
        ALTER TABLE app.hotels DROP CONSTRAINT hotels_property_type_check;
        ALTER TABLE app.hotels ADD CONSTRAINT hotels_property_type_check CHECK (property_type IN ({OLD}));
        """
    )
