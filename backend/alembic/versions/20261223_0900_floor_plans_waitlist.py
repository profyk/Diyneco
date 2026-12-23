"""floor plans and the waitlist: restaurant tables, R2 (D116)

Tenant tables (RLS):
- floor_plans: a named room of an outlet (Inside, Terrace) pointing at its current version.
- floor_plan_versions: the drawn geometry (tables keyed by bookable resource id, walls, zones,
  doors, labels) and its canvas size. Append-only: saving a plan always writes a new version,
  so a reservation can keep the version it was made on (reservations.floor_plan_version_id).
- waitlist_entries: walk-in parties waiting for a table, with the quoted wait; seating one makes
  a walk-in reservation and links it.

Revision ID: 0051
Revises: 0050
Create Date: 2026-12-23 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.floor_plans (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id         uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id        uuid NOT NULL,
          name             text NOT NULL CHECK (length(name) BETWEEN 2 AND 60),
          level            smallint NOT NULL DEFAULT 0 CHECK (level BETWEEN -5 AND 100),  -- 0 = ground
          sort_order       integer NOT NULL DEFAULT 0,
          current_version_id uuid,
          deleted_at       timestamptz,
          created_at       timestamptz NOT NULL DEFAULT now(),
          updated_at       timestamptz NOT NULL DEFAULT now(),
          version          integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, outlet_id) REFERENCES app.outlets(hotel_id, id)
        );
        CREATE UNIQUE INDEX floor_plans_name ON app.floor_plans (outlet_id, lower(name))
          WHERE deleted_at IS NULL;

        CREATE TABLE app.floor_plan_versions (
          id             uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id       uuid NOT NULL REFERENCES app.hotels(id),
          floor_plan_id  uuid NOT NULL,
          number         integer NOT NULL CHECK (number >= 1),
          width          integer NOT NULL CHECK (width BETWEEN 200 AND 5000),
          height         integer NOT NULL CHECK (height BETWEEN 200 AND 5000),
          objects        jsonb NOT NULL CHECK (jsonb_typeof(objects) = 'array'
                           AND jsonb_array_length(objects) <= 500),
          created_by     uuid REFERENCES app.users(id),
          created_at     timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          UNIQUE (floor_plan_id, number),
          FOREIGN KEY (hotel_id, floor_plan_id) REFERENCES app.floor_plans(hotel_id, id)
        );

        ALTER TABLE app.floor_plans
          ADD FOREIGN KEY (hotel_id, current_version_id) REFERENCES app.floor_plan_versions(hotel_id, id);

        ALTER TABLE app.reservations ADD COLUMN floor_plan_version_id uuid;
        ALTER TABLE app.reservations
          ADD FOREIGN KEY (hotel_id, floor_plan_version_id) REFERENCES app.floor_plan_versions(hotel_id, id);

        CREATE TABLE app.waitlist_entries (
          id              uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id        uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id       uuid NOT NULL,
          guest_name      text NOT NULL CHECK (length(guest_name) BETWEEN 2 AND 120),
          guest_phone     text CHECK (guest_phone ~ '^\\+[0-9]{6,15}$'),
          party_size      smallint NOT NULL CHECK (party_size BETWEEN 1 AND 1000),
          quoted_minutes  smallint CHECK (quoted_minutes BETWEEN 0 AND 600),
          preferences     text[] NOT NULL DEFAULT '{}',
          note            text CHECK (length(note) <= 500),
          status          text NOT NULL DEFAULT 'waiting'
                            CHECK (status IN ('waiting','notified','seated','left','cancelled')),
          reservation_id  uuid,
          notified_at     timestamptz,
          closed_at       timestamptz,
          created_by      uuid REFERENCES app.users(id),
          created_at      timestamptz NOT NULL DEFAULT now(),
          updated_at      timestamptz NOT NULL DEFAULT now(),
          version         integer NOT NULL DEFAULT 1,
          FOREIGN KEY (hotel_id, outlet_id) REFERENCES app.outlets(hotel_id, id),
          FOREIGN KEY (hotel_id, reservation_id) REFERENCES app.reservations(hotel_id, id),
          CHECK ((status = 'seated') = (reservation_id IS NOT NULL)),
          CHECK ((status IN ('seated','left','cancelled')) = (closed_at IS NOT NULL))
        );
        CREATE INDEX waitlist_entries_open ON app.waitlist_entries (outlet_id, created_at)
          WHERE status IN ('waiting','notified');
        """
    )
    for t in ("floor_plans", "floor_plan_versions", "waitlist_entries"):
        h.tenant_rls(t)
    for t in ("floor_plans", "waitlist_entries"):
        h.updated_at(t)
        h.mutable(t)
    h.append_only("floor_plan_versions")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("floor_plans", "waitlist_entries")
    op.execute("ALTER TABLE app.reservations DROP COLUMN floor_plan_version_id")
    op.execute("ALTER TABLE app.floor_plans DROP COLUMN current_version_id")
    h.drop_tables("waitlist_entries", "floor_plan_versions", "floor_plans")
