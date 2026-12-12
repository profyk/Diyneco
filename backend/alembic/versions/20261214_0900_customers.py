"""customers: traveller accounts for the marketplace (E3, D106)

Control plane (no hotel; a traveller books across many properties):
- customers: name, email (unique, case-insensitive), optional phone, password (Argon2id),
  email verification, failed-login lockout, marketing consent kept with its exact wording and
  time (POPIA s69: opt-in, never preticked), status active/deleted. A deletion request removes
  the person's details and keeps an anonymous row so bookings stay consistent.
- customer_sessions: rotating refresh tokens per device, families revoked on reuse.
- customer_codes: 6-digit codes (hashed) for email verification and password reset; expiry,
  attempts and resend throttle.
- customer_favourites: saved properties.
Bookings stay in each hotel's tenant (bookings.customer_id); a traveller reads only their own
through two narrow definer functions keyed by their id.

Revision ID: 0044
Revises: 0043
Create Date: 2026-12-14 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.customers (
          id                    uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          email                 citext NOT NULL CHECK (length(email) <= 320),
          name                  text NOT NULL CHECK (length(name) BETWEEN 1 AND 120),
          phone                 text CHECK (phone ~ '^\\+[0-9]{6,15}$'),
          country               char(2) CHECK (country ~ '^[A-Z]{2}$'),
          password_hash         text,
          email_verified_at     timestamptz,
          failed_logins         smallint NOT NULL DEFAULT 0,
          locked_until          timestamptz,
          marketing_opt_in      boolean NOT NULL DEFAULT false,
          marketing_consent_text text CHECK (length(marketing_consent_text) <= 500),
          marketing_consent_at  timestamptz,
          status                text NOT NULL DEFAULT 'active' CHECK (status IN ('active','deleted')),
          deleted_at            timestamptz,
          created_at            timestamptz NOT NULL DEFAULT now(),
          updated_at            timestamptz NOT NULL DEFAULT now(),
          CHECK (NOT marketing_opt_in OR (marketing_consent_text IS NOT NULL AND marketing_consent_at IS NOT NULL))
        );
        CREATE UNIQUE INDEX customers_email ON app.customers (email);

        CREATE TABLE app.customer_sessions (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          customer_id   uuid NOT NULL REFERENCES app.customers(id),
          family_id     uuid NOT NULL,
          refresh_hash  bytea NOT NULL UNIQUE,
          user_agent    text,
          ip            inet,
          created_at    timestamptz NOT NULL DEFAULT now(),
          last_used_at  timestamptz NOT NULL DEFAULT now(),
          expires_at    timestamptz NOT NULL,
          revoked_at    timestamptz,
          revoked_reason text
        );
        CREATE INDEX customer_sessions_customer ON app.customer_sessions (customer_id) WHERE revoked_at IS NULL;

        CREATE TABLE app.customer_codes (
          id           uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          customer_id  uuid NOT NULL REFERENCES app.customers(id),
          purpose      text NOT NULL CHECK (purpose IN ('verify_email','reset_password')),
          code_hash    bytea NOT NULL,
          attempts     smallint NOT NULL DEFAULT 0,
          expires_at   timestamptz NOT NULL,
          used_at      timestamptz,
          created_at   timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX customer_codes_lookup ON app.customer_codes (customer_id, purpose, created_at DESC);

        CREATE TABLE app.customer_favourites (
          customer_id  uuid NOT NULL REFERENCES app.customers(id),
          property_id  uuid NOT NULL REFERENCES app.hotels(id),
          created_at   timestamptz NOT NULL DEFAULT now(),
          PRIMARY KEY (customer_id, property_id)
        );

        -- A traveller's own bookings across properties: ids only, by their customer id.
        CREATE FUNCTION app.customer_booking_refs(p_customer uuid)
        RETURNS TABLE (hotel_id uuid, booking_id uuid, arrival_date date)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT b.hotel_id, b.id, b.arrival_date FROM app.bookings b WHERE b.customer_id = p_customer
        $$;
        CREATE FUNCTION app.customer_booking_by_reference(p_customer uuid, p_reference text)
        RETURNS TABLE (hotel_id uuid, booking_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT b.hotel_id, b.id FROM app.bookings b
          WHERE b.customer_id = p_customer AND b.reference = upper(p_reference)
        $$;
        REVOKE ALL ON FUNCTION app.customer_booking_refs(uuid) FROM PUBLIC;
        REVOKE ALL ON FUNCTION app.customer_booking_by_reference(uuid, text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.customer_booking_refs(uuid) TO diyneco_api;
        GRANT EXECUTE ON FUNCTION app.customer_booking_by_reference(uuid, text) TO diyneco_api;
        """
    )
    h.updated_at("customers")
    for t in ("customers", "customer_sessions", "customer_codes"):
        h.mutable(t)
    op.execute("GRANT DELETE ON app.customer_favourites TO diyneco_api")
    op.execute("GRANT DELETE ON app.customer_sessions, app.customer_codes TO diyneco_worker")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("customers")
    op.execute(
        """
        DROP FUNCTION app.customer_booking_by_reference(uuid, text);
        DROP FUNCTION app.customer_booking_refs(uuid);
        """
    )
    h.drop_tables("customer_favourites", "customer_codes", "customer_sessions", "customers")
