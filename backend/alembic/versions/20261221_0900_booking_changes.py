"""booking changes: moving a booking to new dates without losing what was agreed before (D112)

- booking_revisions (tenant, append-only): one row per change, holding the dates, total and
  price snapshot before and after, who changed it and the booking version it started from.
- app.bookings_frozen(): a booking's price may now change only together with its revision row,
  written first in the same transaction for exactly this version and these values. The policy,
  currency and reference still never change.

Revision ID: 0048
Revises: 0047
Create Date: 2026-12-21 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None

FROZEN = """
        CREATE OR REPLACE FUNCTION app.bookings_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.policy_snapshot IS DISTINCT FROM OLD.policy_snapshot
             OR NEW.currency IS DISTINCT FROM OLD.currency
             OR NEW.reference IS DISTINCT FROM OLD.reference
             OR ((NEW.price_snapshot IS DISTINCT FROM OLD.price_snapshot
                  OR NEW.total_minor IS DISTINCT FROM OLD.total_minor){extra}) THEN
            RAISE EXCEPTION 'a booking''s price, policy and reference cannot change'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
"""
WITH_REVISION = """
                 AND NOT EXISTS (
                   SELECT 1 FROM app.booking_revisions r
                   WHERE r.hotel_id = OLD.hotel_id AND r.booking_id = OLD.id
                     AND r.from_version = OLD.version
                     AND r.old_total_minor = OLD.total_minor
                     AND r.old_price_snapshot = OLD.price_snapshot
                     AND r.new_total_minor = NEW.total_minor
                     AND r.new_price_snapshot = NEW.price_snapshot
                     AND r.new_arrival_date = NEW.arrival_date
                     AND r.new_departure_date = NEW.departure_date)"""


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.booking_revisions (
          id                  uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id            uuid NOT NULL REFERENCES app.hotels(id),
          booking_id          uuid NOT NULL,
          from_version        integer NOT NULL,
          actor_id            uuid,
          actor_kind          text NOT NULL CHECK (actor_kind IN ('staff','customer')),
          old_arrival_date    date NOT NULL,
          old_departure_date  date NOT NULL,
          old_total_minor     bigint NOT NULL CHECK (old_total_minor >= 0),
          old_price_snapshot  jsonb NOT NULL,
          new_arrival_date    date NOT NULL,
          new_departure_date  date NOT NULL,
          new_total_minor     bigint NOT NULL CHECK (new_total_minor >= 0),
          new_price_snapshot  jsonb NOT NULL,
          currency            char(3) NOT NULL,
          created_at          timestamptz NOT NULL DEFAULT now(),
          UNIQUE (booking_id, from_version),
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id),
          CHECK (new_departure_date > new_arrival_date)
        );
        """
    )
    h.tenant_rls("booking_revisions")
    h.append_only("booking_revisions")
    op.execute(FROZEN.replace("{extra}", WITH_REVISION))


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("booking_revisions")
    op.execute(FROZEN.replace("{extra}", ""))
    h.drop_tables("booking_revisions")
