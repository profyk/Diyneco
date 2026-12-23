"""reservations: one engine for every time-based booking (tables, meeting rooms, spa rooms,
staff and activity sessions), with overlaps refused by the database (R1, D115)

Tenant tables (RLS):
- outlets: a place that takes reservations inside a property (restaurant, bar, venue, spa,
  activity, co-working) with its booking rules: slot interval, default duration, turnover
  buffer, lead time, how far ahead, party sizes, whether guests choose their own table, whether
  the business approves each request, and the free-cancellation window.
- outlet_hours: opening periods per weekday (several per day, e.g. lunch and dinner).
- bookable_resources: what is reserved: a table, a room, a desk, a treatment room, a staff
  member, equipment. Capacity range, zone, features, online-bookable flag.
- reservations: one per party or event: reference (DT + 8 Crockford characters), channel,
  status, time in UTC (shown in the hotel's zone), party, contact, hold expiry.
- resource_bookings: what occupies a resource and when: a reservation (one row per resource,
  so a large party can hold joined tables) or a block (maintenance, private event). Its end
  includes the turnover buffer. A trigger locks the resource row and refuses any active overlap
  (held reservations whose hold ran out do not count), so two reservations can never hold the
  same table at the same time, whatever the code path or concurrency.
- reservation_events: append-only history of every move, attributable.

Definer functions give a traveller only their own reservations across properties.
Hotel permissions: reservations.read, reservations.manage, outlets.manage.

Revision ID: 0050
Revises: 0049
Create Date: 2026-12-22 10:00
"""

from alembic import op

import alembic_helpers as h

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

DESK = "'hotel_owner','hotel_admin','general_manager','reception_manager','receptionist','room_service_manager'"
MANAGERS = "'hotel_owner','hotel_admin','general_manager'"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.outlets (
          id                 uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id           uuid NOT NULL REFERENCES app.hotels(id),
          kind               text NOT NULL CHECK (kind IN ('restaurant','bar','venue','spa','activity','coworking')),
          name               text NOT NULL CHECK (length(name) BETWEEN 2 AND 80),
          description        text CHECK (length(description) <= 2000),
          published          boolean NOT NULL DEFAULT false,
          slot_minutes       smallint NOT NULL DEFAULT 15 CHECK (slot_minutes IN (5,10,15,20,30,60)),
          duration_minutes   smallint NOT NULL DEFAULT 90 CHECK (duration_minutes BETWEEN 15 AND 1440),
          buffer_minutes     smallint NOT NULL DEFAULT 15 CHECK (buffer_minutes BETWEEN 0 AND 240),
          lead_minutes       smallint NOT NULL DEFAULT 60 CHECK (lead_minutes BETWEEN 0 AND 10080),
          max_days_ahead     smallint NOT NULL DEFAULT 60 CHECK (max_days_ahead BETWEEN 1 AND 550),
          min_party          smallint NOT NULL DEFAULT 1 CHECK (min_party BETWEEN 1 AND 500),
          max_party          smallint NOT NULL DEFAULT 8 CHECK (max_party BETWEEN 1 AND 500),
          guest_selects_resource boolean NOT NULL DEFAULT false,
          requires_approval  boolean NOT NULL DEFAULT false,
          cancel_free_hours  smallint NOT NULL DEFAULT 2 CHECK (cancel_free_hours BETWEEN 0 AND 720),
          policy_note        text CHECK (length(policy_note) <= 1000),
          deleted_at         timestamptz,
          created_at         timestamptz NOT NULL DEFAULT now(),
          updated_at         timestamptz NOT NULL DEFAULT now(),
          version            integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          CHECK (max_party >= min_party)
        );

        CREATE TABLE app.outlet_hours (
          id         uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id   uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id  uuid NOT NULL,
          weekday    smallint NOT NULL CHECK (weekday BETWEEN 0 AND 6),  -- 0 = Monday
          opens      time NOT NULL,
          closes     time NOT NULL,
          FOREIGN KEY (hotel_id, outlet_id) REFERENCES app.outlets(hotel_id, id) ON DELETE CASCADE,
          CHECK (closes > opens)
        );
        CREATE INDEX outlet_hours_outlet ON app.outlet_hours (outlet_id, weekday);

        CREATE TABLE app.bookable_resources (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id     uuid NOT NULL,
          kind          text NOT NULL CHECK (kind IN ('table','room','desk','treatment_room','staff','equipment','session')),
          label         text NOT NULL CHECK (length(label) BETWEEN 1 AND 40),
          zone          text CHECK (length(zone) <= 60),
          min_capacity  smallint NOT NULL DEFAULT 1 CHECK (min_capacity BETWEEN 1 AND 1000),
          max_capacity  smallint NOT NULL CHECK (max_capacity BETWEEN 1 AND 1000),
          features      text[] NOT NULL DEFAULT '{}',
          online        boolean NOT NULL DEFAULT true,
          sort_order    integer NOT NULL DEFAULT 0,
          deleted_at    timestamptz,
          created_at    timestamptz NOT NULL DEFAULT now(),
          updated_at    timestamptz NOT NULL DEFAULT now(),
          version       integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, outlet_id) REFERENCES app.outlets(hotel_id, id),
          CHECK (max_capacity >= min_capacity),
          CHECK (cardinality(features) <= 20)
        );
        CREATE UNIQUE INDEX bookable_resources_label ON app.bookable_resources (outlet_id, lower(label))
          WHERE deleted_at IS NULL;

        CREATE TABLE app.reservations (
          id                uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id          uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id         uuid NOT NULL,
          reference         text NOT NULL UNIQUE CHECK (reference ~ '^DT[0-9A-HJKMNP-TV-Z]{8}$'),
          channel           text NOT NULL CHECK (channel IN ('marketplace','direct','phone','walk_in','tablet')),
          customer_id       uuid,
          stay_id           uuid,
          status            text NOT NULL CHECK (status IN ('held','pending_approval','confirmed','arrived','seated',
                              'completed','cancelled','declined','no_show','expired')),
          starts_at         timestamptz NOT NULL,
          ends_at           timestamptz NOT NULL,
          party_size        smallint NOT NULL CHECK (party_size BETWEEN 1 AND 1000),
          guest_name        text NOT NULL CHECK (length(guest_name) BETWEEN 2 AND 120),
          guest_email       text CHECK (length(guest_email) <= 320),
          guest_phone       text CHECK (guest_phone ~ '^\\+[0-9]{6,15}$'),
          occasion          text CHECK (length(occasion) <= 60),
          special_requests  text CHECK (length(special_requests) <= 1000),
          preferences       text[] NOT NULL DEFAULT '{}',
          hold_expires_at   timestamptz,
          cancelled_at      timestamptz,
          cancel_reason     text CHECK (length(cancel_reason) <= 1000),
          created_by        uuid REFERENCES app.users(id),
          created_at        timestamptz NOT NULL DEFAULT now(),
          updated_at        timestamptz NOT NULL DEFAULT now(),
          version           integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, outlet_id) REFERENCES app.outlets(hotel_id, id),
          FOREIGN KEY (hotel_id, stay_id) REFERENCES app.stays(hotel_id, id),
          CHECK (ends_at > starts_at),
          CHECK ((status = 'held') = (hold_expires_at IS NOT NULL)),
          CHECK (status NOT IN ('cancelled','declined','no_show') OR cancelled_at IS NOT NULL)
        );
        CREATE INDEX reservations_outlet_time ON app.reservations (outlet_id, starts_at);
        CREATE INDEX reservations_held ON app.reservations (hold_expires_at) WHERE status = 'held';
        CREATE INDEX reservations_customer ON app.reservations (customer_id) WHERE customer_id IS NOT NULL;

        CREATE TABLE app.resource_bookings (
          id              uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id        uuid NOT NULL REFERENCES app.hotels(id),
          resource_id     uuid NOT NULL,
          reservation_id  uuid,
          kind            text NOT NULL CHECK (kind IN ('reservation','block')),
          reason          text CHECK (length(reason) <= 200),
          starts_at       timestamptz NOT NULL,
          ends_at         timestamptz NOT NULL,   -- includes the turnover buffer
          active          boolean NOT NULL DEFAULT true,
          created_by      uuid REFERENCES app.users(id),
          created_at      timestamptz NOT NULL DEFAULT now(),
          updated_at      timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, resource_id) REFERENCES app.bookable_resources(hotel_id, id),
          FOREIGN KEY (hotel_id, reservation_id) REFERENCES app.reservations(hotel_id, id),
          CHECK (ends_at > starts_at),
          CHECK ((kind = 'reservation') = (reservation_id IS NOT NULL)),
          CHECK (kind = 'reservation' OR reason IS NOT NULL)
        );
        CREATE INDEX resource_bookings_time ON app.resource_bookings (resource_id, starts_at) WHERE active;
        CREATE INDEX resource_bookings_reservation ON app.resource_bookings (reservation_id);

        -- The last line of defence against double booking: whatever inserts or moves a
        -- booking waits on the resource's row, then finds no active overlap or fails.
        CREATE FUNCTION app.resource_bookings_no_overlap() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF NOT NEW.active THEN
            RETURN NEW;
          END IF;
          PERFORM 1 FROM app.bookable_resources
            WHERE id = NEW.resource_id AND hotel_id = NEW.hotel_id FOR UPDATE;
          IF EXISTS (
            SELECT 1 FROM app.resource_bookings o
            LEFT JOIN app.reservations r ON r.id = o.reservation_id
            WHERE o.resource_id = NEW.resource_id AND o.active AND o.id <> NEW.id
              AND o.starts_at < NEW.ends_at AND NEW.starts_at < o.ends_at
              AND NOT coalesce(r.status = 'held' AND r.hold_expires_at <= now(), false)
          ) THEN
            RAISE EXCEPTION 'this resource is already booked for that time'
              USING ERRCODE = 'exclusion_violation';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER resource_bookings_no_overlap
          BEFORE INSERT OR UPDATE OF resource_id, starts_at, ends_at, active ON app.resource_bookings
          FOR EACH ROW EXECUTE FUNCTION app.resource_bookings_no_overlap();

        CREATE TABLE app.reservation_events (
          id              uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id        uuid NOT NULL REFERENCES app.hotels(id),
          reservation_id  uuid NOT NULL,
          actor_id        uuid,
          actor_kind      text NOT NULL CHECK (actor_kind IN ('staff','customer','system','platform')),
          action          text NOT NULL CHECK (length(action) BETWEEN 2 AND 60),
          from_status     text,
          to_status       text,
          note            text CHECK (length(note) <= 1000),
          created_at      timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, reservation_id) REFERENCES app.reservations(hotel_id, id)
        );
        CREATE INDEX reservation_events_reservation ON app.reservation_events (reservation_id, created_at);

        CREATE FUNCTION app.customer_reservation_refs(p_customer uuid)
        RETURNS TABLE (hotel_id uuid, reservation_id uuid, starts_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT r.hotel_id, r.id, r.starts_at FROM app.reservations r WHERE r.customer_id = p_customer
        $$;
        CREATE FUNCTION app.customer_reservation_by_reference(p_customer uuid, p_reference text)
        RETURNS TABLE (hotel_id uuid, reservation_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT r.hotel_id, r.id FROM app.reservations r
          WHERE r.customer_id = p_customer AND r.reference = upper(p_reference)
        $$;
        REVOKE ALL ON FUNCTION app.customer_reservation_refs(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION app.customer_reservation_by_reference(uuid, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.customer_reservation_refs(uuid) TO diyneco_api;
        GRANT EXECUTE ON FUNCTION app.customer_reservation_by_reference(uuid, text) TO diyneco_api;
        """
    )
    op.execute(
        f"""
        INSERT INTO app.permissions (code, scope, description, sensitive) VALUES
          ('reservations.read', 'hotel', 'View table, venue and appointment reservations', false),
          ('reservations.manage', 'hotel', 'Take, seat, move and cancel reservations; block tables', false),
          ('outlets.manage', 'hotel', 'Set up restaurants, venues and spas, their hours, tables and rules', false);
        INSERT INTO app.role_permissions (role_id, permission_code)
          SELECT r.id, p.code FROM app.roles r CROSS JOIN (VALUES ('reservations.read'), ('reservations.manage')) p(code)
          WHERE r.hotel_id IS NULL AND r.code IN ({DESK});
        INSERT INTO app.role_permissions (role_id, permission_code)
          SELECT r.id, 'outlets.manage' FROM app.roles r WHERE r.hotel_id IS NULL AND r.code IN ({MANAGERS});
        """
    )
    for t in ("outlets", "outlet_hours", "bookable_resources", "reservations", "resource_bookings", "reservation_events"):
        h.tenant_rls(t)
    for t in ("outlets", "bookable_resources", "reservations", "resource_bookings"):
        h.updated_at(t)
        h.mutable(t)
    op.execute("GRANT DELETE ON app.outlet_hours TO diyneco_api")
    h.append_only("reservation_events")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("reservations", "outlets")
    op.execute(
        """
        DROP FUNCTION app.customer_reservation_by_reference(uuid, text);
        DROP FUNCTION app.customer_reservation_refs(uuid);
        DELETE FROM app.role_permissions WHERE permission_code IN
          ('reservations.read','reservations.manage','outlets.manage');
        DELETE FROM app.permissions WHERE code IN ('reservations.read','reservations.manage','outlets.manage');
        """
    )
    h.drop_tables(
        "reservation_events", "resource_bookings", "reservations", "bookable_resources", "outlet_hours", "outlets"
    )
    op.execute("DROP FUNCTION IF EXISTS app.resource_bookings_no_overlap()")
