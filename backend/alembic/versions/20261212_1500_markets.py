"""markets: opening a country is configuration with compliance gates, not code (D102)

Control plane (no hotel, no personal data):
- markets: one row per country Diyneco has started to open. `marketplace_status` is
  closed (no marketplace activity), listing (properties can be verified and prepare listings;
  travellers cannot book yet) or live (travellers can find and book). Hotel signups stay
  governed by operational_countries (D84), independently.
- market_checks: the per-country launch checklist (data protection registration, where data is
  stored, legal documents, consumer law, taxes and levies, payment route, local legal review),
  each with who confirmed it, when and a note. A market goes live only when every item is
  done and its verification document list is confirmed (no draft rows).

South Africa starts at `listing`: properties can be verified now; going live waits for the
checklist (see docs/ecosystem/01-compliance-register.md).

Revision ID: 0040
Revises: 0039
Create Date: 2026-12-12 15:00
"""

from alembic import op

import alembic_helpers as h

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

ITEMS = "'data_protection','data_location','legal_documents','consumer_law','tax_rules','payment_route','legal_review'"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        f"""
        CREATE TABLE app.markets (
          country              char(2) PRIMARY KEY CHECK (country ~ '^[A-Z]{{2}}$'),
          marketplace_status   text NOT NULL DEFAULT 'closed' CHECK (marketplace_status IN ('closed','listing','live')),
          status_changed_at    timestamptz NOT NULL DEFAULT now(),
          status_changed_by    uuid REFERENCES app.users(id),
          notes                text CHECK (length(notes) <= 4000),
          created_at           timestamptz NOT NULL DEFAULT now(),
          updated_at           timestamptz NOT NULL DEFAULT now(),
          version              integer NOT NULL DEFAULT 1
        );
        CREATE TABLE app.market_checks (
          country     char(2) NOT NULL REFERENCES app.markets(country),
          item        text NOT NULL CHECK (item IN ({ITEMS})),
          done        boolean NOT NULL DEFAULT false,
          note        text CHECK (length(note) <= 2000),
          checked_by  uuid REFERENCES app.users(id),
          checked_at  timestamptz,
          PRIMARY KEY (country, item),
          CHECK (NOT done OR (checked_by IS NOT NULL AND checked_at IS NOT NULL))
        );
        INSERT INTO app.markets (country, marketplace_status, notes) VALUES
          ('ZA', 'listing', 'First market. Verification open; booking waits for the launch checklist.');
        INSERT INTO app.market_checks (country, item)
          SELECT 'ZA', unnest(ARRAY[{ITEMS}]);
        """
    )
    h.updated_at("markets")
    h.mutable("markets")
    h.mutable("market_checks")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.drop_tables("market_checks", "markets")
