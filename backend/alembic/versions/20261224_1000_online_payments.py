"""online payments into the property's own provider account (D121)

- payment_providers: which plug-ins Diyneco has switched on; the admin panel can pause one.
- payment_connections (RLS): a property's account at a provider. The keys are one encrypted
  document (credentials_enc) and are erased when the property disconnects.
- guest_payments (RLS): one checkout for a stay's bill or a restaurant bill, with the part that
  went to the bill and the tip. Settled only from the provider's own answer.
- guest_refunds (RLS): money going back, for a stay, a restaurant bill or a booking. Sent by the
  worker, repeated safely under the same key until the provider answers.
- booking_payment_attempts.connection_id: a booking paid into the property's account.
- check_payments: method `online`, which belongs to no till.
- tips.confirmed_by may be empty: the guest chose the tip on their own phone.

Revision ID: 0055
Revises: 0054
Create Date: 2026-12-24 10:00
"""

from alembic import op

import alembic_helpers as h

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None

ROLES = "diyneco_api, diyneco_worker"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.payment_providers (
          name        text PRIMARY KEY CHECK (name ~ '^[a-z]{2,20}$'),
          enabled     boolean NOT NULL DEFAULT true,
          note        text CHECK (length(note) <= 300),
          updated_by  uuid REFERENCES app.users(id),
          updated_at  timestamptz NOT NULL DEFAULT now()
        );
        INSERT INTO app.payment_providers (name) VALUES ('stitch'), ('sandbox');

        CREATE TABLE app.payment_connections (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id         uuid NOT NULL REFERENCES app.hotels(id),
          provider         text NOT NULL REFERENCES app.payment_providers(name),
          test_mode        boolean NOT NULL,
          credentials_enc  bytea,
          shown            jsonb NOT NULL DEFAULT '{}',
          methods          text[] NOT NULL CHECK (cardinality(methods) BETWEEN 1 AND 10),
          for_stays        boolean NOT NULL DEFAULT true,
          for_restaurant   boolean NOT NULL DEFAULT true,
          for_bookings     boolean NOT NULL DEFAULT true,
          checked_at       timestamptz,
          last_problem     text CHECK (length(last_problem) <= 300),
          created_by       uuid REFERENCES app.users(id),
          created_at       timestamptz NOT NULL DEFAULT now(),
          updated_at       timestamptz NOT NULL DEFAULT now(),
          disconnected_at  timestamptz,
          UNIQUE (hotel_id, id),
          CHECK ((disconnected_at IS NULL) = (credentials_enc IS NOT NULL))
        );
        CREATE UNIQUE INDEX payment_connections_one_live ON app.payment_connections (hotel_id)
          WHERE disconnected_at IS NULL;

        CREATE TABLE app.guest_payments (
          id                uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id          uuid NOT NULL REFERENCES app.hotels(id),
          connection_id     uuid NOT NULL,
          customer_id       uuid NOT NULL REFERENCES app.customers(id),
          purpose           text NOT NULL CHECK (purpose IN ('stay', 'restaurant')),
          stay_id           uuid,
          check_id          uuid,
          reference         text NOT NULL,
          provider          text NOT NULL,
          provider_ref      text,
          checkout_url      text,
          amount_minor      bigint NOT NULL CHECK (amount_minor > 0),
          tip_minor         bigint NOT NULL DEFAULT 0 CHECK (tip_minor >= 0),
          currency          char(3) NOT NULL,
          test_mode         boolean NOT NULL,
          status            text NOT NULL DEFAULT 'pending'
                            CHECK (status IN ('pending', 'succeeded', 'failed', 'cancelled', 'expired')),
          applied_minor     bigint NOT NULL DEFAULT 0 CHECK (applied_minor >= 0),
          tip_applied_minor bigint NOT NULL DEFAULT 0 CHECK (tip_applied_minor >= 0),
          created_at        timestamptz NOT NULL DEFAULT now(),
          expires_at        timestamptz NOT NULL,
          next_check_at     timestamptz NOT NULL DEFAULT now(),
          settled_at        timestamptz,
          UNIQUE (hotel_id, id),
          UNIQUE (provider, provider_ref),
          FOREIGN KEY (hotel_id, connection_id) REFERENCES app.payment_connections(hotel_id, id),
          FOREIGN KEY (hotel_id, stay_id) REFERENCES app.stays(hotel_id, id),
          FOREIGN KEY (hotel_id, check_id) REFERENCES app.checks(hotel_id, id),
          CHECK ((purpose = 'stay') = (stay_id IS NOT NULL)),
          CHECK ((purpose = 'restaurant') = (check_id IS NOT NULL)),
          CHECK ((status = 'pending') = (settled_at IS NULL)),
          CHECK (status = 'succeeded' OR applied_minor + tip_applied_minor = 0)
        );
        CREATE INDEX guest_payments_list ON app.guest_payments (hotel_id, id DESC);
        CREATE INDEX guest_payments_due ON app.guest_payments (next_check_at) WHERE status = 'pending';

        ALTER TABLE app.booking_payment_attempts
          ADD COLUMN connection_id uuid,
          ADD COLUMN next_check_at timestamptz NOT NULL DEFAULT now(),
          ADD CONSTRAINT booking_attempts_connection
            FOREIGN KEY (hotel_id, connection_id) REFERENCES app.payment_connections(hotel_id, id);
        CREATE INDEX booking_attempts_due ON app.booking_payment_attempts (next_check_at)
          WHERE status = 'pending' AND connection_id IS NOT NULL;

        CREATE TABLE app.guest_refunds (
          id                 uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id           uuid NOT NULL REFERENCES app.hotels(id),
          connection_id      uuid NOT NULL,
          guest_payment_id   uuid,
          booking_attempt_id uuid,
          kind               text NOT NULL CHECK (kind IN ('not_needed', 'booking', 'staff')),
          amount_minor       bigint NOT NULL CHECK (amount_minor > 0),
          currency           char(3) NOT NULL,
          reason             text NOT NULL CHECK (length(reason) BETWEEN 2 AND 300),
          status             text NOT NULL
                             CHECK (status IN ('requested', 'declined', 'queued', 'sent', 'succeeded', 'failed')),
          round              integer NOT NULL DEFAULT 1 CHECK (round BETWEEN 1 AND 50),
          tries              integer NOT NULL DEFAULT 0,
          provider_ref       text,
          problem            text CHECK (length(problem) <= 300),
          next_try_at        timestamptz NOT NULL DEFAULT now(),
          requested_by       uuid REFERENCES app.users(id),
          decided_by         uuid REFERENCES app.users(id),
          created_at         timestamptz NOT NULL DEFAULT now(),
          settled_at         timestamptz,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, connection_id) REFERENCES app.payment_connections(hotel_id, id),
          FOREIGN KEY (hotel_id, guest_payment_id) REFERENCES app.guest_payments(hotel_id, id),
          FOREIGN KEY (hotel_id, booking_attempt_id) REFERENCES app.booking_payment_attempts(hotel_id, id),
          CHECK (num_nonnulls(guest_payment_id, booking_attempt_id) = 1),
          CHECK ((kind = 'staff') = (requested_by IS NOT NULL)),
          CHECK (decided_by IS NULL OR decided_by <> requested_by)
        );
        CREATE INDEX guest_refunds_payment ON app.guest_refunds (guest_payment_id);
        CREATE INDEX guest_refunds_attempt ON app.guest_refunds (booking_attempt_id);
        CREATE INDEX guest_refunds_due ON app.guest_refunds (next_try_at) WHERE status IN ('queued', 'sent');

        ALTER TABLE app.check_payments ADD COLUMN guest_payment_id uuid;
        ALTER TABLE app.check_payments ADD CONSTRAINT check_payments_guest_payment
          FOREIGN KEY (hotel_id, guest_payment_id) REFERENCES app.guest_payments(hotel_id, id);
        ALTER TABLE app.check_payments DROP CONSTRAINT check_payments_method_check;
        ALTER TABLE app.check_payments ADD CONSTRAINT check_payments_method_check
          CHECK (method IN ('cash', 'card_terminal', 'room_charge', 'online'));
        ALTER TABLE app.check_payments DROP CONSTRAINT check_payments_check1;
        ALTER TABLE app.check_payments ADD CONSTRAINT check_payments_till
          CHECK (method IN ('room_charge', 'online') OR shift_id IS NOT NULL);
        ALTER TABLE app.check_payments ADD CONSTRAINT check_payments_online
          CHECK ((method = 'online') = (guest_payment_id IS NOT NULL));
        CREATE UNIQUE INDEX check_payments_once ON app.check_payments (guest_payment_id)
          WHERE reverses_id IS NULL;

        ALTER TABLE app.tips ALTER COLUMN confirmed_by DROP NOT NULL;

        -- Which hotel a customer's payment, or a provider's notice, belongs to.
        CREATE FUNCTION app.guest_payment_hotel(p_id uuid, p_customer uuid) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT hotel_id FROM app.guest_payments WHERE id = p_id AND customer_id = p_customer
        $$;
        CREATE FUNCTION app.payment_connection_hotel(p_id uuid) RETURNS uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT hotel_id FROM app.payment_connections WHERE id = p_id AND disconnected_at IS NULL
        $$;
        -- What the worker asks the providers about next, over all hotels.
        CREATE FUNCTION app.online_payments_due(p_limit integer)
        RETURNS TABLE (kind text, hotel_id uuid, id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          (SELECT 'payment', p.hotel_id, p.id FROM app.guest_payments p
            WHERE p.status = 'pending' AND p.next_check_at <= now() ORDER BY p.next_check_at LIMIT p_limit)
          UNION ALL
          (SELECT 'booking', a.hotel_id, a.id FROM app.booking_payment_attempts a
            WHERE a.status = 'pending' AND a.connection_id IS NOT NULL AND a.next_check_at <= now()
            ORDER BY a.next_check_at LIMIT p_limit)
          UNION ALL
          (SELECT 'refund', r.hotel_id, r.id FROM app.guest_refunds r
            WHERE r.status IN ('queued', 'sent') AND r.next_try_at <= now()
            ORDER BY r.next_try_at LIMIT p_limit)
        $$;
        -- The admin panel's overview: who is connected and whether payments work. No guest data.
        CREATE FUNCTION app.admin_payment_connections()
        RETURNS TABLE (hotel_id uuid, hotel_name text, country text, provider text, test_mode boolean,
          connected_at timestamptz, checked_at timestamptz, last_problem text, currency text,
          paid_count bigint, paid_minor bigint, waiting bigint, refunds_failed bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT h.id, h.name, h.country::text, c.provider, c.test_mode, c.created_at, c.checked_at,
            c.last_problem, s.currency::text,
            (SELECT count(*) FROM app.guest_payments p WHERE p.connection_id = c.id
              AND p.status = 'succeeded' AND p.settled_at > now() - interval '30 days'),
            (SELECT coalesce(sum(p.applied_minor + p.tip_applied_minor), 0)::bigint FROM app.guest_payments p
              WHERE p.connection_id = c.id AND p.status = 'succeeded'
                AND p.settled_at > now() - interval '30 days'),
            (SELECT count(*) FROM app.guest_payments p WHERE p.connection_id = c.id AND p.status = 'pending'),
            (SELECT count(*) FROM app.guest_refunds r WHERE r.connection_id = c.id AND r.status = 'failed')
          FROM app.payment_connections c
          JOIN app.hotels h ON h.id = c.hotel_id
          JOIN app.hotel_settings s ON s.hotel_id = c.hotel_id
          WHERE c.disconnected_at IS NULL ORDER BY h.name
        $$;
        """
    )
    for fn, roles in (
        ("guest_payment_hotel(uuid, uuid)", "diyneco_api"),
        ("payment_connection_hotel(uuid)", "diyneco_api"),
        ("online_payments_due(integer)", ROLES),
        ("admin_payment_connections()", "diyneco_api"),
    ):
        op.execute(f"REVOKE ALL ON FUNCTION app.{fn} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION app.{fn} TO {roles}")
    for t in ("payment_connections", "guest_payments", "guest_refunds"):
        h.tenant_rls(t)
        h.mutable(t)
    h.mutable("payment_providers")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("guest_payments", "guest_refunds", "payment_connections")
    op.execute(
        """
        DROP FUNCTION app.admin_payment_connections();
        DROP FUNCTION app.online_payments_due(integer);
        DROP FUNCTION app.payment_connection_hotel(uuid);
        DROP FUNCTION app.guest_payment_hotel(uuid, uuid);
        ALTER TABLE app.tips ALTER COLUMN confirmed_by SET NOT NULL;
        DROP INDEX app.check_payments_once;
        ALTER TABLE app.check_payments DROP CONSTRAINT check_payments_online;
        ALTER TABLE app.check_payments DROP CONSTRAINT check_payments_till;
        ALTER TABLE app.check_payments ADD CONSTRAINT check_payments_check1
          CHECK (method = 'room_charge' OR shift_id IS NOT NULL);
        ALTER TABLE app.check_payments DROP CONSTRAINT check_payments_method_check;
        ALTER TABLE app.check_payments ADD CONSTRAINT check_payments_method_check
          CHECK (method IN ('cash', 'card_terminal', 'room_charge'));
        ALTER TABLE app.check_payments DROP COLUMN guest_payment_id;
        DROP INDEX app.booking_attempts_due;
        ALTER TABLE app.booking_payment_attempts DROP COLUMN next_check_at;
        """
    )
    h.drop_tables("guest_refunds", "guest_payments")
    op.execute("ALTER TABLE app.booking_payment_attempts DROP COLUMN connection_id")
    h.drop_tables("payment_connections", "payment_providers")
