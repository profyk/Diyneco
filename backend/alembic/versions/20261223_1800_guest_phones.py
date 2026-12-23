"""guest phones: a guest's own phone joins the stay beside the room tablet (D118)

- hotel_settings.guest_phones_enabled: the property's switch for it.
- stays.check_in_requested_at / check_out_requested_at: what the guest asked for on their phone;
  reception completes both.
- orders.customer_id, service_requests.customer_id: who asked, when it came from a phone.
- stay_phones (RLS): travellers linked to a stay with the code on the room tablet. A traveller
  who booked it needs no row. A link is worth nothing once the stay ends.
- stay_phone_codes (RLS): those codes, hashed, short-lived and used once.
- Two SECURITY DEFINER lookups, because a traveller belongs to no hotel: the live stays of one
  traveller, and the stay a code belongs to.

Revision ID: 0053
Revises: 0052
Create Date: 2026-12-23 18:00
"""

from alembic import op

import alembic_helpers as h

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        ALTER TABLE app.hotel_settings ADD COLUMN guest_phones_enabled boolean NOT NULL DEFAULT true;
        ALTER TABLE app.stays ADD COLUMN check_in_requested_at timestamptz,
                              ADD COLUMN check_out_requested_at timestamptz;
        ALTER TABLE app.orders ADD COLUMN customer_id uuid REFERENCES app.customers(id);
        ALTER TABLE app.service_requests ADD COLUMN customer_id uuid REFERENCES app.customers(id);
        ALTER TABLE app.service_requests DROP CONSTRAINT service_requests_check;
        ALTER TABLE app.service_requests ADD CONSTRAINT service_requests_from CHECK (
          CASE source WHEN 'guest' THEN num_nonnulls(device_id, customer_id) = 1
                      ELSE num_nonnulls(device_id, customer_id) = 0 END);

        CREATE TABLE app.stay_phones (
          id           uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id     uuid NOT NULL REFERENCES app.hotels(id),
          stay_id      uuid NOT NULL,
          customer_id  uuid NOT NULL REFERENCES app.customers(id),
          joined_at    timestamptz NOT NULL DEFAULT now(),
          removed_at   timestamptz,
          FOREIGN KEY (hotel_id, stay_id) REFERENCES app.stays(hotel_id, id)
        );
        CREATE UNIQUE INDEX stay_phones_one ON app.stay_phones (stay_id, customer_id)
          WHERE removed_at IS NULL;
        CREATE INDEX stay_phones_customer ON app.stay_phones (customer_id) WHERE removed_at IS NULL;

        CREATE TABLE app.stay_phone_codes (
          id          uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id    uuid NOT NULL REFERENCES app.hotels(id),
          stay_id     uuid NOT NULL,
          code_hash   bytea NOT NULL UNIQUE,
          expires_at  timestamptz NOT NULL,
          used_at     timestamptz,
          created_at  timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, stay_id) REFERENCES app.stays(hotel_id, id)
        );
        CREATE INDEX stay_phone_codes_stay ON app.stay_phone_codes (stay_id);

        CREATE FUNCTION app.customer_live_stays(p_customer uuid)
        RETURNS TABLE (hotel_id uuid, stay_id uuid, booked boolean)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT s.hotel_id, s.id, bool_or(x.booked) FROM (
            SELECT b.hotel_id, b.stay_id, true AS booked FROM app.bookings b
             WHERE b.customer_id = p_customer AND b.status IN ('confirmed', 'completed')
            UNION ALL
            SELECT p.hotel_id, p.stay_id, false FROM app.stay_phones p
             WHERE p.customer_id = p_customer AND p.removed_at IS NULL
          ) x JOIN app.stays s ON s.hotel_id = x.hotel_id AND s.id = x.stay_id
          WHERE s.status IN ('active', 'checkout_pending') OR (s.status = 'reserved' AND x.booked)
          GROUP BY s.hotel_id, s.id
        $$;
        CREATE FUNCTION app.stay_of_phone_code(p_hash bytea)
        RETURNS TABLE (hotel_id uuid, stay_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT c.hotel_id, c.stay_id FROM app.stay_phone_codes c
          JOIN app.stays s ON s.hotel_id = c.hotel_id AND s.id = c.stay_id
          WHERE c.code_hash = p_hash AND c.used_at IS NULL AND c.expires_at > now() AND s.status = 'active'
        $$;
        REVOKE ALL ON FUNCTION app.customer_live_stays(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION app.stay_of_phone_code(bytea) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.customer_live_stays(uuid) TO diyneco_api;
        GRANT EXECUTE ON FUNCTION app.stay_of_phone_code(bytea) TO diyneco_api;
        """
    )
    for t in ("stay_phones", "stay_phone_codes"):
        h.tenant_rls(t)
        h.mutable(t)


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("stay_phones")
    op.execute(
        """
        DROP FUNCTION app.stay_of_phone_code(bytea);
        DROP FUNCTION app.customer_live_stays(uuid);
        """
    )
    h.drop_tables("stay_phone_codes", "stay_phones")
    # The old rule comes back first: it refuses while a request made on a phone exists.
    op.execute(
        """
        ALTER TABLE app.service_requests DROP CONSTRAINT service_requests_from;
        ALTER TABLE app.service_requests ADD CONSTRAINT service_requests_check
          CHECK ((source = 'guest') = (device_id IS NOT NULL));
        ALTER TABLE app.service_requests DROP COLUMN customer_id;
        ALTER TABLE app.orders DROP COLUMN customer_id;
        ALTER TABLE app.stays DROP COLUMN check_out_requested_at, DROP COLUMN check_in_requested_at;
        ALTER TABLE app.hotel_settings DROP COLUMN guest_phones_enabled;
        """
    )
