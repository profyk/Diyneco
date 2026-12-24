"""traveller sign-in through Supabase Auth, and push notifications (D122, D123)

- customers.auth_user_id: the Supabase Auth user who proves this traveller's identity.
- customers.language, profile_completed_at, notify_push: the profile form and its choices.
- customer_push_devices: phones that asked for notifications, tied to the sign-in that asked, so
  signing out (or being signed out) ends them.
- customer_notifications: what a traveller was told; the app's inbox.
- customer_push_deliveries: one row per notification and phone, sent by the worker.

These tables belong to no hotel (like customers) and are reached only through the traveller's id.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-25 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        ALTER TABLE app.customers
          ADD COLUMN auth_user_id uuid UNIQUE,
          ADD COLUMN language text CHECK (language IN ('en', 'pt', 'fr')),
          ADD COLUMN profile_completed_at timestamptz,
          ADD COLUMN notify_push boolean NOT NULL DEFAULT true;

        CREATE TABLE app.customer_push_devices (
          id           uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          customer_id  uuid NOT NULL REFERENCES app.customers(id),
          family_id    uuid NOT NULL,
          platform     text NOT NULL CHECK (platform IN ('ios', 'android')),
          token        text NOT NULL UNIQUE CHECK (length(token) BETWEEN 20 AND 200),
          created_at   timestamptz NOT NULL DEFAULT now(),
          updated_at   timestamptz NOT NULL DEFAULT now(),
          disabled_at  timestamptz
        );
        CREATE INDEX customer_push_devices_customer ON app.customer_push_devices (customer_id)
          WHERE disabled_at IS NULL;

        CREATE TABLE app.customer_notifications (
          id           uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          customer_id  uuid NOT NULL REFERENCES app.customers(id),
          kind         text NOT NULL CHECK (kind ~ '^[a-z_]{2,40}$'),
          title        text NOT NULL CHECK (length(title) BETWEEN 1 AND 120),
          body         text NOT NULL CHECK (length(body) BETWEEN 1 AND 300),
          link         text CHECK (link ~ '^/' AND length(link) <= 200),
          dedupe_key   text NOT NULL CHECK (length(dedupe_key) <= 120),
          created_at   timestamptz NOT NULL DEFAULT now(),
          read_at      timestamptz,
          UNIQUE (customer_id, dedupe_key)
        );
        CREATE INDEX customer_notifications_newest ON app.customer_notifications (customer_id, created_at DESC);

        CREATE TABLE app.customer_push_deliveries (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          notification_id  uuid NOT NULL REFERENCES app.customer_notifications(id) ON DELETE CASCADE,
          device_id        uuid NOT NULL REFERENCES app.customer_push_devices(id) ON DELETE CASCADE,
          status           text NOT NULL DEFAULT 'pending'
                           CHECK (status IN ('pending', 'sent', 'delivered', 'failed')),
          attempts         smallint NOT NULL DEFAULT 0,
          next_try_at      timestamptz NOT NULL DEFAULT now(),
          ticket           text,
          problem          text CHECK (length(problem) <= 200),
          created_at       timestamptz NOT NULL DEFAULT now(),
          UNIQUE (notification_id, device_id)
        );
        CREATE INDEX customer_push_deliveries_due ON app.customer_push_deliveries (next_try_at)
          WHERE status IN ('pending', 'sent');
        """
    )
    h.updated_at("customer_push_devices")
    for t in ("customer_push_devices", "customer_notifications", "customer_push_deliveries"):
        h.mutable(t)
        op.execute(f"GRANT DELETE ON app.{t} TO diyneco_api, diyneco_worker")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    # Dropping the link would lock these travellers out: they have no password here.
    op.execute(
        """
        DO $$ BEGIN IF EXISTS (SELECT 1 FROM app.customers WHERE auth_user_id IS NOT NULL) THEN
          RAISE EXCEPTION 'refusing to downgrade: travellers sign in through Supabase Auth'; END IF; END $$
        """
    )
    h.drop_tables("customer_push_deliveries", "customer_notifications", "customer_push_devices")
    op.execute(
        """
        ALTER TABLE app.customers DROP COLUMN notify_push, DROP COLUMN profile_completed_at,
          DROP COLUMN language, DROP COLUMN auth_user_id;
        """
    )
