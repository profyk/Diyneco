"""restaurant service: bills and bar tabs, tills and cash-up, waiter tips, stock (D117)

Tenant tables (RLS):
- checks, check_items: a table's bill or a bar tab, and what was ordered on it. Items go to the
  kitchen or bar station when sent. Separate from app.orders, which always belong to a hotel stay.
- check_payments (append-only): money taken for a bill. A correction is a new row with the
  negated amounts (reverses_id), never a change.
- till_shifts, till_movements (movements append-only): one person's till at one outlet, from the
  opening float to the counted cash and a manager's approval.
- tip_entries (append-only): each person's tip ledger. Earned, shared out or in, and paid out;
  what a person is owed is the sum.
- suppliers, stock_items, recipe_lines, stock_movements (movements append-only): back-of-house
  stock. on_hand_milli is kept in step with the movements in the same transaction. Quantities are
  whole thousandths of the item's unit, so no rounding creeps in.

Adds menu_items.is_alcohol (serving it needs an age check on the bill), the roles Restaurant
manager, Waiter and Bartender, and the permissions service.use, service.manage, stock.read and
stock.manage.

Revision ID: 0052
Revises: 0051
Create Date: 2026-12-23 15:00
"""

from alembic import op

import alembic_helpers as h

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

APPEND_ONLY = ("check_payments", "till_movements", "tip_entries", "stock_movements")
MUTABLE = ("checks", "check_items", "till_shifts", "suppliers", "stock_items")
ALL = (
    "check_sequences", "checks", "check_items", "till_shifts", "check_payments", "till_movements",
    "tip_entries", "suppliers", "stock_items", "recipe_lines", "stock_movements",
)  # fmt: skip

PERMISSIONS = {
    "service.use": "Open bills and bar tabs, order, take payment, and run your own till",
    "service.manage": "Void served items, reverse payments, approve cash-ups, share and pay out tips",
    "stock.read": "View stock, suppliers and recipes",
    "stock.manage": "Receive, count and write off stock; set up items, suppliers and recipes",
}
ROLES = {
    "restaurant_manager": "Restaurant Manager",
    "waiter": "Waiter",
    "bartender": "Bartender",
}
MANAGERS = ("hotel_owner", "hotel_admin", "general_manager")
GRANTS = {
    **{r: tuple(PERMISSIONS) for r in MANAGERS},
    "room_service_manager": ("service.use",),
    "finance_manager": ("stock.read",),
    "kitchen_manager": ("stock.read", "stock.manage"),
    "restaurant_manager": (
        *PERMISSIONS, "hotel.read", "menu.read", "menu.manage", "menu.availability", "kitchen.view",
        "kitchen.update", "reservations.read", "reservations.manage", "outlets.manage", "reports.read",
    ),
    "waiter": ("service.use", "menu.read", "reservations.read", "reservations.manage"),
    "bartender": (
        "service.use", "stock.read", "menu.read", "menu.availability", "kitchen.view", "kitchen.update",
        "reservations.read", "reservations.manage",
    ),
}  # fmt: skip


def _q(s: str) -> str:
    return "'" + s.replace("'", "''") + "'"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        ALTER TABLE app.menu_items ADD COLUMN is_alcohol boolean NOT NULL DEFAULT false;

        CREATE TABLE app.check_sequences (
          hotel_id     uuid PRIMARY KEY REFERENCES app.hotels(id),
          next_number  bigint NOT NULL DEFAULT 1001
        );

        CREATE TABLE app.checks (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id         uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id        uuid NOT NULL,
          number           bigint NOT NULL,
          kind             text NOT NULL CHECK (kind IN ('table','tab')),
          label            text CHECK (length(label) BETWEEN 1 AND 60),
          resource_id      uuid,
          reservation_id   uuid,
          covers           smallint NOT NULL DEFAULT 1 CHECK (covers BETWEEN 1 AND 1000),
          server_id        uuid NOT NULL REFERENCES app.users(id),
          status           text NOT NULL DEFAULT 'open' CHECK (status IN ('open','paid','voided')),
          currency         char(3) NOT NULL,
          age_checked_by   uuid REFERENCES app.users(id),
          age_checked_at   timestamptz,
          void_reason      text,
          opened_by        uuid REFERENCES app.users(id),
          closed_at        timestamptz,
          created_at       timestamptz NOT NULL DEFAULT now(),
          updated_at       timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          UNIQUE (hotel_id, number),
          FOREIGN KEY (hotel_id, outlet_id)      REFERENCES app.outlets(hotel_id, id),
          FOREIGN KEY (hotel_id, resource_id)    REFERENCES app.bookable_resources(hotel_id, id),
          FOREIGN KEY (hotel_id, reservation_id) REFERENCES app.reservations(hotel_id, id),
          CHECK (kind = 'tab' OR resource_id IS NOT NULL),
          CHECK (kind = 'table' OR label IS NOT NULL),
          CHECK ((status = 'open') = (closed_at IS NULL)),
          CHECK (status <> 'voided' OR void_reason IS NOT NULL)
        );
        CREATE INDEX checks_open ON app.checks(hotel_id, outlet_id) WHERE status = 'open';
        CREATE INDEX checks_closed ON app.checks(hotel_id, outlet_id, closed_at) WHERE status <> 'open';

        CREATE TABLE app.check_items (
          id                uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id          uuid NOT NULL,
          check_id          uuid NOT NULL,
          menu_item_id      uuid NOT NULL,
          station_id        uuid NOT NULL,
          name              text NOT NULL,
          charge_category   text NOT NULL,
          unit_price_minor  bigint NOT NULL CHECK (unit_price_minor >= 0),
          quantity          integer NOT NULL CHECK (quantity BETWEEN 1 AND 99),
          line_total_minor  bigint NOT NULL,
          vat_rate_bp       integer NOT NULL,
          vat_minor         bigint NOT NULL,
          modifiers         jsonb NOT NULL DEFAULT '[]',
          note              text CHECK (length(note) <= 200),
          seat              smallint CHECK (seat BETWEEN 1 AND 1000),
          course            smallint NOT NULL DEFAULT 1 CHECK (course BETWEEN 1 AND 9),
          status            text NOT NULL DEFAULT 'new'
                              CHECK (status IN ('new','sent','preparing','ready','served','voided')),
          added_by          uuid REFERENCES app.users(id),
          sent_at           timestamptz,
          ready_at          timestamptz,
          served_at         timestamptz,
          voided_at         timestamptz,
          voided_by         uuid REFERENCES app.users(id),
          void_reason       text,
          created_at        timestamptz NOT NULL DEFAULT now(),
          updated_at        timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, check_id)     REFERENCES app.checks(hotel_id, id),
          FOREIGN KEY (hotel_id, menu_item_id) REFERENCES app.menu_items(hotel_id, id),
          FOREIGN KEY (hotel_id, station_id)   REFERENCES app.kitchen_stations(hotel_id, id),
          CHECK (line_total_minor = unit_price_minor * quantity),
          CHECK ((status = 'voided') = (voided_at IS NOT NULL))
        );
        CREATE INDEX check_items_check ON app.check_items(check_id);
        CREATE INDEX check_items_station ON app.check_items(hotel_id, station_id)
          WHERE status IN ('sent','preparing','ready');

        CREATE TABLE app.till_shifts (
          id                   uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id             uuid NOT NULL,
          outlet_id            uuid NOT NULL,
          user_id              uuid NOT NULL REFERENCES app.users(id),
          status               text NOT NULL DEFAULT 'open' CHECK (status IN ('open','counted','approved')),
          currency             char(3) NOT NULL,
          float_minor          bigint NOT NULL CHECK (float_minor >= 0),
          expected_cash_minor  bigint,
          counted_cash_minor   bigint CHECK (counted_cash_minor >= 0),
          expected_card_minor  bigint,
          counted_card_minor   bigint CHECK (counted_card_minor >= 0),
          note                 text CHECK (length(note) <= 500),
          counted_at           timestamptz,
          approved_by          uuid REFERENCES app.users(id),
          approved_at          timestamptz,
          approval_note        text CHECK (length(approval_note) <= 500),
          created_at           timestamptz NOT NULL DEFAULT now(),
          updated_at           timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, outlet_id) REFERENCES app.outlets(hotel_id, id),
          CHECK (status = 'open' OR (expected_cash_minor IS NOT NULL AND counted_cash_minor IS NOT NULL
                 AND expected_card_minor IS NOT NULL AND counted_card_minor IS NOT NULL
                 AND counted_at IS NOT NULL)),
          CHECK ((status = 'approved') = (approved_by IS NOT NULL)),
          CHECK (approved_by IS NULL OR approved_by <> user_id)     -- nobody approves their own till
        );
        CREATE UNIQUE INDEX till_shifts_one_open ON app.till_shifts(hotel_id, outlet_id, user_id)
          WHERE status = 'open';

        CREATE TABLE app.check_payments (
          id                 uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id           uuid NOT NULL,
          check_id           uuid NOT NULL,
          shift_id           uuid,
          method             text NOT NULL CHECK (method IN ('cash','card_terminal','room_charge')),
          amount_minor       bigint NOT NULL,
          tip_minor          bigint NOT NULL DEFAULT 0,
          tendered_minor     bigint CHECK (tendered_minor >= 0),
          currency           char(3) NOT NULL,
          terminal_reference text,
          stay_id            uuid,
          reverses_id        uuid UNIQUE,
          reason             text,
          business_date      date NOT NULL,
          taken_by           uuid REFERENCES app.users(id),
          created_at         timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, check_id)    REFERENCES app.checks(hotel_id, id),
          FOREIGN KEY (hotel_id, shift_id)    REFERENCES app.till_shifts(hotel_id, id),
          FOREIGN KEY (hotel_id, stay_id)     REFERENCES app.stays(hotel_id, id),
          FOREIGN KEY (hotel_id, reverses_id) REFERENCES app.check_payments(hotel_id, id),
          CHECK ((reverses_id IS NULL AND amount_minor >= 0 AND tip_minor >= 0 AND amount_minor + tip_minor > 0)
                 OR (reverses_id IS NOT NULL AND amount_minor <= 0 AND tip_minor <= 0 AND reason IS NOT NULL)),
          CHECK (method = 'room_charge' OR shift_id IS NOT NULL),
          CHECK ((method = 'room_charge') = (stay_id IS NOT NULL)),
          CHECK (method <> 'room_charge' OR tip_minor = 0),
          CHECK (method <> 'card_terminal' OR terminal_reference ~ '^[A-Za-z0-9-]{4,20}$'),
          CHECK (tendered_minor IS NULL OR (method = 'cash' AND tendered_minor >= amount_minor + tip_minor))
        );
        CREATE INDEX check_payments_check ON app.check_payments(check_id);
        CREATE INDEX check_payments_shift ON app.check_payments(shift_id);
        CREATE INDEX check_payments_day ON app.check_payments(hotel_id, business_date);

        CREATE TABLE app.till_movements (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL,
          shift_id      uuid NOT NULL,
          kind          text NOT NULL CHECK (kind IN ('paid_in','paid_out','safe_drop','tip_payout')),
          amount_minor  bigint NOT NULL CHECK (amount_minor > 0),
          reason        text NOT NULL CHECK (length(reason) BETWEEN 2 AND 200),
          created_by    uuid REFERENCES app.users(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, shift_id) REFERENCES app.till_shifts(hotel_id, id)
        );
        CREATE INDEX till_movements_shift ON app.till_movements(shift_id);

        CREATE TABLE app.tip_entries (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          outlet_id     uuid NOT NULL,
          user_id       uuid NOT NULL REFERENCES app.users(id),
          kind          text NOT NULL CHECK (kind IN ('earned','reversed','share_out','share_in','paid_out')),
          amount_minor  bigint NOT NULL,
          currency      char(3) NOT NULL,
          payment_id    uuid,
          movement_id   uuid,
          batch_id      uuid,
          paid_by       text CHECK (paid_by IN ('till','payroll')),
          note          text CHECK (length(note) <= 200),
          business_date date NOT NULL,
          created_by    uuid REFERENCES app.users(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, outlet_id)   REFERENCES app.outlets(hotel_id, id),
          FOREIGN KEY (hotel_id, payment_id)  REFERENCES app.check_payments(hotel_id, id),
          FOREIGN KEY (hotel_id, movement_id) REFERENCES app.till_movements(hotel_id, id),
          CHECK (CASE WHEN kind IN ('earned','share_in') THEN amount_minor > 0 ELSE amount_minor < 0 END),
          CHECK ((kind IN ('earned','reversed')) = (payment_id IS NOT NULL)),
          CHECK ((kind IN ('share_out','share_in')) = (batch_id IS NOT NULL)),
          CHECK ((kind = 'paid_out') = (paid_by IS NOT NULL))
        );
        CREATE INDEX tip_entries_person ON app.tip_entries(hotel_id, outlet_id, user_id);

        CREATE TABLE app.suppliers (
          id          uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id    uuid NOT NULL REFERENCES app.hotels(id),
          name        text NOT NULL CHECK (length(name) BETWEEN 2 AND 120),
          phone       text,
          email       text,
          note        text CHECK (length(note) <= 500),
          deleted_at  timestamptz,
          created_at  timestamptz NOT NULL DEFAULT now(),
          updated_at  timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id)
        );
        CREATE UNIQUE INDEX suppliers_name ON app.suppliers(hotel_id, lower(name)) WHERE deleted_at IS NULL;

        CREATE TABLE app.stock_items (
          id              uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id        uuid NOT NULL REFERENCES app.hotels(id),
          name            text NOT NULL CHECK (length(name) BETWEEN 2 AND 120),
          area            text NOT NULL CHECK (area IN ('kitchen','bar','store')),
          unit            text NOT NULL CHECK (unit IN ('each','kg','l','bottle','case','portion')),
          supplier_id     uuid,
          on_hand_milli   bigint NOT NULL DEFAULT 0,
          reorder_milli   bigint NOT NULL DEFAULT 0 CHECK (reorder_milli >= 0),
          par_milli       bigint NOT NULL DEFAULT 0 CHECK (par_milli >= 0),
          unit_cost_minor bigint NOT NULL DEFAULT 0 CHECK (unit_cost_minor >= 0),
          currency        char(3) NOT NULL,
          deleted_at      timestamptz,
          created_at      timestamptz NOT NULL DEFAULT now(),
          updated_at      timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, supplier_id) REFERENCES app.suppliers(hotel_id, id)
        );
        CREATE UNIQUE INDEX stock_items_name ON app.stock_items(hotel_id, area, lower(name))
          WHERE deleted_at IS NULL;

        CREATE TABLE app.recipe_lines (
          hotel_id        uuid NOT NULL,
          menu_item_id    uuid NOT NULL,
          stock_item_id   uuid NOT NULL,
          quantity_milli  bigint NOT NULL CHECK (quantity_milli > 0),
          PRIMARY KEY (menu_item_id, stock_item_id),
          FOREIGN KEY (hotel_id, menu_item_id)  REFERENCES app.menu_items(hotel_id, id),
          FOREIGN KEY (hotel_id, stock_item_id) REFERENCES app.stock_items(hotel_id, id)
        );
        CREATE INDEX recipe_lines_stock ON app.recipe_lines(stock_item_id);

        CREATE TABLE app.stock_movements (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id         uuid NOT NULL,
          stock_item_id    uuid NOT NULL,
          kind             text NOT NULL CHECK (kind IN ('received','sold','returned','wasted','counted')),
          quantity_milli   bigint NOT NULL,
          balance_milli    bigint NOT NULL,
          unit_cost_minor  bigint NOT NULL CHECK (unit_cost_minor >= 0),
          supplier_id      uuid,
          check_item_id    uuid,
          reference        text CHECK (length(reference) <= 60),
          reason           text CHECK (length(reason) <= 200),
          created_by       uuid REFERENCES app.users(id),
          created_at       timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, stock_item_id) REFERENCES app.stock_items(hotel_id, id),
          FOREIGN KEY (hotel_id, supplier_id)   REFERENCES app.suppliers(hotel_id, id),
          FOREIGN KEY (hotel_id, check_item_id) REFERENCES app.check_items(hotel_id, id),
          CHECK (CASE kind WHEN 'received' THEN quantity_milli > 0 WHEN 'returned' THEN quantity_milli > 0
                           WHEN 'sold' THEN quantity_milli < 0 WHEN 'wasted' THEN quantity_milli < 0
                           ELSE true END),
          CHECK (kind <> 'wasted' OR reason IS NOT NULL),
          CHECK ((kind IN ('sold','returned')) = (check_item_id IS NOT NULL))
        );
        CREATE INDEX stock_movements_item ON app.stock_movements(stock_item_id, created_at DESC);
        CREATE INDEX stock_movements_check_item ON app.stock_movements(check_item_id)
          WHERE check_item_id IS NOT NULL;
        """
    )
    for t in ALL:
        h.tenant_rls(t)
    for t in MUTABLE:
        h.updated_at(t)
        h.mutable(t)
    h.mutable("check_sequences")
    op.execute("GRANT DELETE ON app.recipe_lines TO diyneco_api")
    for t in APPEND_ONLY:
        h.append_only(t)
    op.execute(
        "INSERT INTO app.permissions (code, scope, description, sensitive) VALUES "
        + ", ".join(f"({_q(c)}, 'hotel', {_q(d)}, false)" for c, d in PERMISSIONS.items())
    )
    op.execute(
        "INSERT INTO app.roles (code, name, is_system) VALUES "
        + ", ".join(f"({_q(c)}, {_q(n)}, true)" for c, n in ROLES.items())
    )
    op.execute(
        "INSERT INTO app.role_permissions (role_id, permission_code) SELECT r.id, v.perm FROM (VALUES "
        + ", ".join(f"({_q(r)}, {_q(p)})" for r, perms in GRANTS.items() for p in perms)
        + ") AS v(role_code, perm) JOIN app.roles r ON r.code = v.role_code AND r.hotel_id IS NULL"
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("checks", "till_shifts", "stock_items", "suppliers")
    roles = ", ".join(_q(r) for r in ROLES)
    perms = ", ".join(_q(p) for p in PERMISSIONS)
    # A role someone holds is not removed under them: the foreign key refuses, as intended.
    op.execute(
        f"""
        DELETE FROM app.role_permissions WHERE permission_code IN ({perms})
          OR role_id IN (SELECT id FROM app.roles WHERE hotel_id IS NULL AND code IN ({roles}));
        DELETE FROM app.roles WHERE hotel_id IS NULL AND code IN ({roles});
        DELETE FROM app.permissions WHERE code IN ({perms});
        """
    )
    h.drop_tables(*reversed(ALL))
    op.execute("ALTER TABLE app.menu_items DROP COLUMN is_alcohol")
