"""booking payments: online payment of marketplace bookings through the provider adapter, with
an append-only money ledger and refunds (E5, D111)

Tenant tables (RLS):
- booking_payment_attempts: one checkout per attempt (provider, provider reference, amount,
  status pending/succeeded/failed/cancelled/expired, test mode). Settled only from the server
  side (the provider's status or webhook; the sandbox page in test mode), never from a browser
  redirect.
- booking_money (append-only): every payment and refund actually recorded against a booking,
  in the booking's currency; corrections are new rows. Refunds of a payment that arrived after
  its hold expired are marked late_payment.

Live collection of travellers' money stays off until the owner decides the collection model
(compliance register 5.1); in production only the sandbox is refused and online payment is
unavailable.

Revision ID: 0047
Revises: 0046
Create Date: 2026-12-15 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        """
        CREATE TABLE app.booking_payment_attempts (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          booking_id    uuid NOT NULL,
          provider      text NOT NULL CHECK (provider IN ('sandbox','stitch','payfast','peach','paystack')),
          provider_ref  text UNIQUE,
          amount_minor  bigint NOT NULL CHECK (amount_minor > 0),
          currency      char(3) NOT NULL,
          status        text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','succeeded','failed','cancelled','expired')),
          test_mode     boolean NOT NULL,
          created_at    timestamptz NOT NULL DEFAULT now(),
          settled_at    timestamptz,
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id)
        );
        CREATE INDEX booking_attempts_booking ON app.booking_payment_attempts (booking_id);

        CREATE TABLE app.booking_money (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          booking_id    uuid NOT NULL,
          attempt_id    uuid,
          kind          text NOT NULL CHECK (kind IN ('payment','refund')),
          reason        text NOT NULL CHECK (reason IN ('booking','cancellation','late_payment','property_cancelled','adjustment')),
          amount_minor  bigint NOT NULL CHECK (amount_minor > 0),
          currency      char(3) NOT NULL,
          provider      text NOT NULL,
          provider_ref  text,
          test_mode     boolean NOT NULL,
          created_at    timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id),
          FOREIGN KEY (hotel_id, attempt_id) REFERENCES app.booking_payment_attempts(hotel_id, id)
        );
        CREATE INDEX booking_money_booking ON app.booking_money (booking_id);
        CREATE UNIQUE INDEX booking_money_one_payment_per_attempt ON app.booking_money (attempt_id) WHERE kind = 'payment';
        """
    )
    h.tenant_rls("booking_payment_attempts")
    h.tenant_rls("booking_money")
    h.mutable("booking_payment_attempts")
    h.append_only("booking_money")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("booking_money", "booking_payment_attempts")
    h.drop_tables("booking_money", "booking_payment_attempts")
