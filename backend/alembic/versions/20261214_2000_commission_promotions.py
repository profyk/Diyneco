"""commission and promotions (E6, E8, D110)

Control plane:
- commission_rules: the marketplace commission in basis points by scope, most specific first:
  property, property type, country, default. Effective-dated; the default (1500 = 15 %, the
  brief's starting figure) is seeded and changed in the admin panel, never in code.
- promotions: paid featured placements for a listed property, with dates and price; always shown
  labelled "Sponsored", and only ever for a property in the public projection (verified, live).

Tenant table (RLS, append-only):
- commission_entries: one accrual per completed marketplace stay (checked out), with the
  booking's gross, VAT, levies, the commission base (accommodation excluding VAT and levies),
  the rate, the commission and the property's proceeds; corrections are reversing entries.

Revision ID: 0046
Revises: 0045
Create Date: 2026-12-14 20:00
"""

from alembic import op

import alembic_helpers as h

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.commission_rules (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          scope         text NOT NULL CHECK (scope IN ('default','country','property_type','property')),
          scope_key     text NOT NULL DEFAULT '',
          rate_bp       integer NOT NULL CHECK (rate_bp BETWEEN 0 AND 5000),
          starts_on     date NOT NULL,
          ends_on       date,
          note          text CHECK (length(note) <= 500),
          created_by    uuid REFERENCES app.users(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          CHECK ((scope = 'default') = (scope_key = '')),
          CHECK (ends_on IS NULL OR ends_on >= starts_on)
        );
        CREATE INDEX commission_rules_lookup ON app.commission_rules (scope, scope_key, starts_on);
        INSERT INTO app.commission_rules (scope, rate_bp, starts_on, note)
        VALUES ('default', 1500, '2026-01-01', 'Starting marketplace commission from the owner''s brief (15 %).');

        CREATE TABLE app.commission_entries (
          id                 uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id           uuid NOT NULL REFERENCES app.hotels(id),
          booking_id         uuid NOT NULL,
          kind               text NOT NULL CHECK (kind IN ('accrual','reversal')),
          reverses           uuid,
          business_date      date NOT NULL,
          currency           char(3) NOT NULL,
          gross_minor        bigint NOT NULL,
          vat_minor          bigint NOT NULL,
          levies_minor       bigint NOT NULL,
          base_minor         bigint NOT NULL,
          rate_bp            integer NOT NULL CHECK (rate_bp BETWEEN 0 AND 5000),
          commission_minor   bigint NOT NULL,
          proceeds_minor     bigint NOT NULL,
          rule_id            uuid REFERENCES app.commission_rules(id),
          created_at         timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id)
        );
        CREATE UNIQUE INDEX commission_one_accrual ON app.commission_entries (booking_id) WHERE kind = 'accrual';
        CREATE INDEX commission_entries_month ON app.commission_entries (hotel_id, business_date);

        CREATE TABLE app.promotions (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          property_id   uuid NOT NULL REFERENCES app.hotels(id),
          kind          text NOT NULL DEFAULT 'featured' CHECK (kind IN ('featured')),
          starts_on     date NOT NULL,
          ends_on       date NOT NULL,
          price_minor   bigint NOT NULL DEFAULT 0 CHECK (price_minor >= 0),
          currency      char(3) NOT NULL,
          note          text CHECK (length(note) <= 500),
          cancelled_at  timestamptz,
          created_by    uuid REFERENCES app.users(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          CHECK (ends_on >= starts_on)
        );
        CREATE INDEX promotions_live ON app.promotions (starts_on, ends_on) WHERE cancelled_at IS NULL;

        -- Marketplace figures across properties for the admin dashboard: aggregates only.
        CREATE FUNCTION app.admin_marketplace_facts(p_from date, p_to date)
        RETURNS TABLE (currency char(3), bookings bigint, cancelled bigint, no_shows bigint,
                       gross_minor bigint, commission_minor bigint, stays_completed bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT b.currency,
                 count(*) FILTER (WHERE b.status IN ('confirmed','completed','cancelled','no_show')),
                 count(*) FILTER (WHERE b.status = 'cancelled'),
                 count(*) FILTER (WHERE b.status = 'no_show'),
                 coalesce(sum(b.total_minor) FILTER (WHERE b.status IN ('confirmed','completed')), 0)::bigint,
                 coalesce((SELECT sum(CASE WHEN e.kind = 'accrual' THEN e.commission_minor ELSE -e.commission_minor END)
                           FROM app.commission_entries e
                           WHERE e.currency = b.currency AND e.business_date BETWEEN p_from AND p_to), 0)::bigint,
                 (SELECT count(*) FROM app.commission_entries e
                  WHERE e.currency = b.currency AND e.kind = 'accrual' AND e.business_date BETWEEN p_from AND p_to)
          FROM app.bookings b
          WHERE b.channel = 'marketplace' AND b.created_at::date BETWEEN p_from AND p_to
          GROUP BY b.currency
        $$;
        REVOKE ALL ON FUNCTION app.admin_marketplace_facts(date, date) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.admin_marketplace_facts(date, date) TO diyneco_api;
        """
    )
    h.tenant_rls("commission_entries")
    h.append_only("commission_entries")
    h.mutable("commission_rules")
    h.mutable("promotions")
    op.execute("GRANT INSERT ON app.commission_entries TO diyneco_worker")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("commission_entries", "promotions")
    op.execute("DROP FUNCTION app.admin_marketplace_facts(date, date)")
    h.drop_tables("promotions", "commission_entries", "commission_rules")
