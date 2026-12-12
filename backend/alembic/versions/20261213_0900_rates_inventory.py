"""rates and inventory: rate periods, closures and maintenance blocks, extra-guest prices and
country charges (E2, D103)

Tenant tables (RLS):
- rate_periods: seasonal, weekday or restriction periods for one room type or the whole
  property: an absolute rate or a basis-point adjustment of the base rate, a priority, and
  minimum/maximum stay, closed to arrival and closed to departure. Inclusive dates (nights).
- inventory_blocks: a closure (a room type, or the whole property, cannot be sold) or a
  maintenance block (one room out of inventory) for a range of nights; deleting one releases it.
- room_types gain base_occupancy (guests included in the rate) and the nightly extra-adult and
  extra-child charges.

Control plane:
- country_charges: levies and accommodation taxes by country (and optionally region), effective-
  dated, a percentage of accommodation excluding VAT or a fixed amount per night, per person
  per night or per stay. Draft charges are never applied. Zimbabwe's 2 % tourism levy is seeded
  as a draft (compliance register 9.2) until confirmed.

Availability is computed from rooms, stays and these blocks; a booking (E4) locks its room
type's row while it checks, so no counter table can drift from the stays.

Revision ID: 0041
Revises: 0040
Create Date: 2026-12-13 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        ALTER TABLE app.room_types
          ADD COLUMN base_occupancy     smallint NOT NULL DEFAULT 2 CHECK (base_occupancy BETWEEN 1 AND 20),
          ADD COLUMN extra_adult_minor  bigint NOT NULL DEFAULT 0 CHECK (extra_adult_minor >= 0),
          ADD COLUMN extra_child_minor  bigint NOT NULL DEFAULT 0 CHECK (extra_child_minor >= 0);

        CREATE TABLE app.rate_periods (
          id                   uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id             uuid NOT NULL REFERENCES app.hotels(id),
          room_type_id         uuid,
          name                 text NOT NULL CHECK (length(name) BETWEEN 1 AND 80),
          starts_on            date NOT NULL,
          ends_on              date NOT NULL,
          weekdays             smallint NOT NULL DEFAULT 127 CHECK (weekdays BETWEEN 1 AND 127),
          rate_minor           bigint CHECK (rate_minor >= 0),
          adjust_bp            integer CHECK (adjust_bp BETWEEN -9000 AND 50000),
          priority             smallint NOT NULL DEFAULT 0 CHECK (priority BETWEEN 0 AND 100),
          min_stay             smallint CHECK (min_stay BETWEEN 1 AND 365),
          max_stay             smallint CHECK (max_stay BETWEEN 1 AND 365),
          closed_to_arrival    boolean NOT NULL DEFAULT false,
          closed_to_departure  boolean NOT NULL DEFAULT false,
          created_by           uuid REFERENCES app.users(id),
          created_at           timestamptz NOT NULL DEFAULT now(),
          updated_at           timestamptz NOT NULL DEFAULT now(),
          version              integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, room_type_id) REFERENCES app.room_types(hotel_id, id),
          CHECK (ends_on >= starts_on AND ends_on - starts_on <= 1100),
          CHECK (rate_minor IS NULL OR adjust_bp IS NULL),
          CHECK (min_stay IS NULL OR max_stay IS NULL OR max_stay >= min_stay)
        );
        CREATE INDEX rate_periods_range ON app.rate_periods (hotel_id, starts_on, ends_on);

        CREATE TABLE app.inventory_blocks (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          kind          text NOT NULL CHECK (kind IN ('closure', 'maintenance')),
          room_type_id  uuid,
          room_id       uuid,
          starts_on     date NOT NULL,
          ends_on       date NOT NULL,
          reason        text CHECK (length(reason) <= 500),
          created_by    uuid REFERENCES app.users(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, room_type_id) REFERENCES app.room_types(hotel_id, id),
          FOREIGN KEY (hotel_id, room_id) REFERENCES app.rooms(hotel_id, id),
          CHECK (ends_on >= starts_on AND ends_on - starts_on <= 400),
          CHECK ((kind = 'maintenance') = (room_id IS NOT NULL)),
          CHECK (kind = 'closure' OR room_type_id IS NULL)
        );
        CREATE INDEX inventory_blocks_range ON app.inventory_blocks (hotel_id, starts_on, ends_on);

        CREATE TABLE app.country_charges (
          id             uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          country        char(2) NOT NULL CHECK (country ~ '^[A-Z]{2}$'),
          region_code    text,
          code           text NOT NULL CHECK (code ~ '^[a-z0-9_]{2,40}$'),
          name           text NOT NULL CHECK (length(name) BETWEEN 2 AND 80),
          kind           text NOT NULL CHECK (kind IN ('percent', 'per_night', 'per_person_night', 'per_stay')),
          rate_bp        integer CHECK (rate_bp BETWEEN 1 AND 5000),
          amount_minor   bigint CHECK (amount_minor > 0),
          currency       char(3),
          vat_applies    boolean NOT NULL DEFAULT false,
          collected_for  text CHECK (length(collected_for) <= 120),
          starts_on      date NOT NULL,
          ends_on        date,
          draft          boolean NOT NULL DEFAULT true,
          created_by     uuid REFERENCES app.users(id),
          created_at     timestamptz NOT NULL DEFAULT now(),
          CHECK ((kind = 'percent') = (rate_bp IS NOT NULL)),
          CHECK ((kind = 'percent') = (amount_minor IS NULL)),
          CHECK ((amount_minor IS NULL) = (currency IS NULL)),
          CHECK (ends_on IS NULL OR ends_on >= starts_on)
        );
        CREATE INDEX country_charges_country ON app.country_charges (country, starts_on);
        INSERT INTO app.country_charges (country, code, name, kind, rate_bp, collected_for, starts_on)
        VALUES ('ZW', 'zw_tourism_levy', 'Tourism levy', 'percent', 200, 'Zimbabwe Tourism Authority', '2026-01-01');
        """
    )
    for t in ("rate_periods", "inventory_blocks"):
        h.tenant_rls(t)
    h.updated_at("rate_periods")
    h.mutable("rate_periods")
    op.execute("GRANT DELETE ON app.rate_periods, app.inventory_blocks TO diyneco_api")
    h.mutable("country_charges")
    op.execute("GRANT DELETE ON app.country_charges TO diyneco_api")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.drop_tables("country_charges", "inventory_blocks", "rate_periods")
    op.execute(
        "ALTER TABLE app.room_types DROP COLUMN base_occupancy, DROP COLUMN extra_adult_minor, "
        "DROP COLUMN extra_child_minor"
    )
