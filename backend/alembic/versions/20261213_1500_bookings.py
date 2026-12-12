"""bookings: the booking engine's commercial record, its history and cancellation policies
(E4, D104)

Tenant tables (RLS):
- cancellation_policies: a property's policies as notice tiers ("cancel at least N days before
  arrival: fee X % of the stay"), a late fee and a no-show fee, a non-refundable flag (shown
  with a warning) and one default. CPA s17: the fee must be reasonable and nothing is charged
  when the stay cannot be honoured because of the guest's death or hospitalisation; that path
  is built into cancellation, not into the policy.
- bookings: one per reservation made through the engine (marketplace, phone, direct, walk-in):
  reference, channel, status (held, confirmed, cancelled, no_show, expired, completed), the
  guest's contact, occupancy, payment mode, and the immutable price and policy snapshots
  (a trigger refuses any change to them, so historical prices never move). A held booking
  has hold_expires_at; the worker expires it and releases the room.
- booking_events: append-only history of every move, attributable.
- stays.booking_id: the stay a booking created (one source of truth for the room and the
  folio: every existing screen keeps working for marketplace guests).

Revision ID: 0042
Revises: 0041
Create Date: 2026-12-13 15:00
"""

from alembic import op

import alembic_helpers as h

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.cancellation_policies (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id         uuid NOT NULL REFERENCES app.hotels(id),
          name             text NOT NULL CHECK (length(name) BETWEEN 2 AND 80),
          tiers            jsonb NOT NULL DEFAULT '[]',
          late_fee_bp      integer NOT NULL CHECK (late_fee_bp BETWEEN 0 AND 10000),
          no_show_fee_bp   integer NOT NULL CHECK (no_show_fee_bp BETWEEN 0 AND 10000),
          non_refundable   boolean NOT NULL DEFAULT false,
          is_default       boolean NOT NULL DEFAULT false,
          archived         boolean NOT NULL DEFAULT false,
          created_at       timestamptz NOT NULL DEFAULT now(),
          updated_at       timestamptz NOT NULL DEFAULT now(),
          version          integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          CHECK (jsonb_typeof(tiers) = 'array' AND jsonb_array_length(tiers) <= 6)
        );
        CREATE UNIQUE INDEX cancellation_policies_one_default ON app.cancellation_policies (hotel_id)
          WHERE is_default AND NOT archived;

        CREATE TABLE app.bookings (
          id                     uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id               uuid NOT NULL REFERENCES app.hotels(id),
          reference              text NOT NULL UNIQUE CHECK (reference ~ '^DY[0-9A-HJKMNP-TV-Z]{8}$'),
          channel                text NOT NULL CHECK (channel IN ('marketplace','direct','phone','walk_in')),
          customer_id            uuid,
          status                 text NOT NULL CHECK (status IN ('held','confirmed','cancelled','no_show','expired','completed')),
          room_type_id           uuid NOT NULL,
          stay_id                uuid NOT NULL,
          arrival_date           date NOT NULL,
          departure_date         date NOT NULL,
          adults                 smallint NOT NULL CHECK (adults BETWEEN 1 AND 20),
          children               smallint NOT NULL DEFAULT 0 CHECK (children BETWEEN 0 AND 20),
          guest_name             text NOT NULL CHECK (length(guest_name) BETWEEN 2 AND 120),
          guest_email            text CHECK (length(guest_email) <= 320),
          guest_phone            text CHECK (guest_phone ~ '^\\+[0-9]{6,15}$'),
          special_requests       text CHECK (length(special_requests) <= 1000),
          payment_mode           text NOT NULL CHECK (payment_mode IN ('pay_at_property','online','deposit')),
          currency               char(3) NOT NULL,
          total_minor            bigint NOT NULL CHECK (total_minor >= 0),
          price_snapshot         jsonb NOT NULL,
          policy_snapshot        jsonb NOT NULL,
          hold_expires_at        timestamptz,
          cancelled_at           timestamptz,
          cancel_reason          text CHECK (length(cancel_reason) <= 1000),
          cancel_reason_code     text CHECK (cancel_reason_code IN ('guest_request','death_or_hospitalisation',
                                   'property_request','no_show','payment_not_received','other')),
          cancellation_fee_minor bigint CHECK (cancellation_fee_minor >= 0),
          created_by             uuid REFERENCES app.users(id),
          created_at             timestamptz NOT NULL DEFAULT now(),
          updated_at             timestamptz NOT NULL DEFAULT now(),
          version                integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, room_type_id) REFERENCES app.room_types(hotel_id, id),
          FOREIGN KEY (hotel_id, stay_id) REFERENCES app.stays(hotel_id, id),
          CHECK (departure_date > arrival_date),
          CHECK ((status = 'held') = (hold_expires_at IS NOT NULL)),
          CHECK (status NOT IN ('cancelled','no_show') OR cancelled_at IS NOT NULL)
        );
        CREATE INDEX bookings_arrival ON app.bookings (hotel_id, arrival_date);
        CREATE INDEX bookings_held ON app.bookings (hold_expires_at) WHERE status = 'held';
        CREATE INDEX bookings_customer ON app.bookings (customer_id) WHERE customer_id IS NOT NULL;

        -- The price and the policy a guest agreed to never change afterwards.
        CREATE FUNCTION app.bookings_frozen() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NEW.price_snapshot IS DISTINCT FROM OLD.price_snapshot
             OR NEW.policy_snapshot IS DISTINCT FROM OLD.policy_snapshot
             OR NEW.total_minor IS DISTINCT FROM OLD.total_minor
             OR NEW.currency IS DISTINCT FROM OLD.currency
             OR NEW.reference IS DISTINCT FROM OLD.reference THEN
            RAISE EXCEPTION 'a booking''s price, policy and reference cannot change'
              USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER bookings_frozen BEFORE UPDATE ON app.bookings
          FOR EACH ROW EXECUTE FUNCTION app.bookings_frozen();

        CREATE TABLE app.booking_events (
          id          uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id    uuid NOT NULL REFERENCES app.hotels(id),
          booking_id  uuid NOT NULL,
          actor_id    uuid,
          actor_kind  text NOT NULL CHECK (actor_kind IN ('staff','customer','system','platform')),
          action      text NOT NULL CHECK (length(action) BETWEEN 2 AND 60),
          from_status text,
          to_status   text,
          note        text CHECK (length(note) <= 1000),
          created_at  timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id)
        );
        CREATE INDEX booking_events_booking ON app.booking_events (booking_id, created_at);

        ALTER TABLE app.stays ADD COLUMN booking_id uuid;
        ALTER TABLE app.stays ADD CONSTRAINT stays_booking_fk
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id) DEFERRABLE INITIALLY DEFERRED;
        CREATE UNIQUE INDEX stays_booking ON app.stays (booking_id) WHERE booking_id IS NOT NULL;
        """
    )
    for t in ("cancellation_policies", "bookings", "booking_events"):
        h.tenant_rls(t)
    for t in ("cancellation_policies", "bookings"):
        h.updated_at(t)
        h.mutable(t)
    h.append_only("booking_events")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("bookings")
    op.execute(
        """
        DROP INDEX app.stays_booking;
        ALTER TABLE app.stays DROP CONSTRAINT stays_booking_fk, DROP COLUMN booking_id;
        """
    )
    h.drop_tables("booking_events", "bookings", "cancellation_policies")
    op.execute("DROP FUNCTION IF EXISTS app.bookings_frozen()")
