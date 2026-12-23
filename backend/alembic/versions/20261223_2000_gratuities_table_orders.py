"""gratuities, ordering from the table, menu videos (D119, D120)

- gratuity_defaults: Diyneco's own rule for each area (included, ask or off), edited in the
  admin panel. gratuity_rules (RLS): a property's own rule, which wins over the default.
- Room-service orders and restaurant bills carry the included service as its own amount, never
  inside a price: order_items.service_minor with its VAT, checks.service_bp (fixed when the bill
  opens). tip_entries.source tells service from voluntary tips.
- tip_offer_minor on stays and checks: the tip a guest offered on their phone, taken with the
  payment at reception or by the waiter.
- outlets.guest_orders: may guests order from the table on their phone, and does the waiter
  confirm first. bookable_resources.order_token: what the table's QR code carries.
- check_items.customer_id: ordered by this guest. checks.bill_requested_at: asked for the bill.
- menu_items.video_path.
- Charge category service_charge.

Revision ID: 0054
Revises: 0053
Create Date: 2026-12-23 20:00
"""

from alembic import op

import alembic_helpers as h

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

RULE = """
          area         text NOT NULL CHECK (area IN ('room_service', 'restaurant', 'extras')),
          mode         text NOT NULL CHECK (mode IN ('included', 'ask', 'off')),
          percent_bp   integer NOT NULL DEFAULT 0 CHECK (percent_bp BETWEEN 0 AND 3000),
          suggested_bp integer[] NOT NULL DEFAULT '{}' CHECK (cardinality(suggested_bp) <= 4),
          updated_by   uuid REFERENCES app.users(id),
          updated_at   timestamptz NOT NULL DEFAULT now(),
          CHECK ((mode = 'included') = (percent_bp > 0)),
          CHECK (mode <> 'included' OR area <> 'extras')
"""


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        f"""
        CREATE TABLE app.gratuity_defaults ({RULE}, PRIMARY KEY (area));
        INSERT INTO app.gratuity_defaults (area, mode, percent_bp, suggested_bp) VALUES
          ('room_service', 'included', 1000, '{{}}'),
          ('restaurant',   'included', 1000, '{{}}'),
          ('extras',       'ask',      0,    '{{1000,1500,2000}}');
        CREATE TABLE app.gratuity_rules (
          hotel_id uuid NOT NULL REFERENCES app.hotels(id), {RULE}, PRIMARY KEY (hotel_id, area));

        ALTER TABLE app.order_items
          ADD COLUMN service_minor bigint NOT NULL DEFAULT 0 CHECK (service_minor >= 0),
          ADD COLUMN service_vat_minor bigint NOT NULL DEFAULT 0 CHECK (service_vat_minor >= 0);
        ALTER TABLE app.orders
          ADD COLUMN service_minor bigint NOT NULL DEFAULT 0 CHECK (service_minor >= 0),
          ADD COLUMN service_bp integer NOT NULL DEFAULT 0 CHECK (service_bp BETWEEN 0 AND 3000);
        ALTER TABLE app.orders DROP CONSTRAINT orders_check;
        ALTER TABLE app.orders ADD CONSTRAINT orders_total
          CHECK (total_minor = subtotal_minor + fee_minor + service_minor);

        ALTER TABLE app.checks
          ADD COLUMN service_bp integer NOT NULL DEFAULT 0 CHECK (service_bp BETWEEN 0 AND 3000),
          ADD COLUMN tip_offer_minor bigint CHECK (tip_offer_minor >= 0),
          ADD COLUMN bill_requested_at timestamptz;
        ALTER TABLE app.stays ADD COLUMN tip_offer_minor bigint CHECK (tip_offer_minor >= 0);
        ALTER TABLE app.check_items ADD COLUMN customer_id uuid REFERENCES app.customers(id);
        ALTER TABLE app.tip_entries ADD COLUMN source text NOT NULL DEFAULT 'tip'
          CHECK (source IN ('tip', 'service'));

        ALTER TABLE app.outlets ADD COLUMN guest_orders text NOT NULL DEFAULT 'approve'
          CHECK (guest_orders IN ('off', 'approve', 'direct'));
        ALTER TABLE app.bookable_resources ADD COLUMN order_token text NOT NULL UNIQUE
          DEFAULT encode(extensions.gen_random_bytes(12), 'hex');
        ALTER TABLE app.menu_items ADD COLUMN video_path text;

        CREATE FUNCTION app.table_by_order_token(p_token text)
        RETURNS TABLE (hotel_id uuid, outlet_id uuid, resource_id uuid)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT r.hotel_id, r.outlet_id, r.id FROM app.bookable_resources r
          JOIN app.outlets o ON o.hotel_id = r.hotel_id AND o.id = r.outlet_id
          WHERE r.order_token = p_token AND r.deleted_at IS NULL AND o.deleted_at IS NULL
            AND o.kind IN ('restaurant', 'bar') AND o.guest_orders <> 'off'
        $$;
        REVOKE ALL ON FUNCTION app.table_by_order_token(text) FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.table_by_order_token(text) TO diyneco_api;
        INSERT INTO app.charge_categories (code, name, revenue_group, is_revenue)
          VALUES ('service_charge', 'Service for staff', 'other', true);
        """
    )
    h.tenant_rls("gratuity_rules")
    h.mutable("gratuity_rules")
    h.mutable("gratuity_defaults")
    op.execute("GRANT DELETE ON app.gratuity_rules TO diyneco_api")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    # The old rules come back first: each refuses while a row still carries included service.
    op.execute(
        """
        ALTER TABLE app.orders DROP CONSTRAINT orders_total;
        ALTER TABLE app.orders ADD CONSTRAINT orders_check CHECK (total_minor = subtotal_minor + fee_minor);
        DO $$ BEGIN IF EXISTS (SELECT 1 FROM app.checks WHERE service_bp > 0) THEN
          RAISE EXCEPTION 'refusing to downgrade: bills carry included service'; END IF; END $$;
        DELETE FROM app.charge_categories WHERE hotel_id IS NULL AND code = 'service_charge';
        DROP FUNCTION app.table_by_order_token(text);
        ALTER TABLE app.menu_items DROP COLUMN video_path;
        ALTER TABLE app.bookable_resources DROP COLUMN order_token;
        ALTER TABLE app.outlets DROP COLUMN guest_orders;
        ALTER TABLE app.tip_entries DROP COLUMN source;
        ALTER TABLE app.check_items DROP COLUMN customer_id;
        ALTER TABLE app.stays DROP COLUMN tip_offer_minor;
        ALTER TABLE app.checks DROP COLUMN bill_requested_at, DROP COLUMN tip_offer_minor,
                               DROP COLUMN service_bp;
        ALTER TABLE app.orders DROP COLUMN service_bp, DROP COLUMN service_minor;
        ALTER TABLE app.order_items DROP COLUMN service_vat_minor, DROP COLUMN service_minor;
        """
    )
    h.drop_tables("gratuity_rules", "gratuity_defaults")
