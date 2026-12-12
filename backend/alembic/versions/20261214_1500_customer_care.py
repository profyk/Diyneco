"""customer care: verified-stay reviews, review reports, support tickets and traveller
notification preferences (E7, D109)

Tenant tables (RLS):
- reviews: one per booking, only after the stay was checked out, from the traveller who
  booked; overall and six sub-scores 1-10; title and text; status published/hidden; the
  property's public response. Properties can respond and report, never hide (no manipulation).
- review_reports: reports from travellers, the public or the property, resolved by Diyneco.

Control plane (no hotel_id column: a ticket may concern a traveller, a property or both):
- support_tickets: numbered, category, subject, booking reference, status, priority, assignee.
- support_messages: append-only thread; internal notes visible only to Diyneco staff.

customers gain notify_reminders and notify_review_requests (service emails a traveller may
switch off); listing_properties gains rating_x10 and review_count for search and cards.

Revision ID: 0045
Revises: 0044
Create Date: 2026-12-14 15:00
"""

from alembic import op

import alembic_helpers as h

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    scores = ",\n          ".join(
        f"{c} smallint CHECK ({c} BETWEEN 1 AND 10)"
        for c in ("cleanliness", "location", "staff", "comfort", "facilities", "value")
    )
    op.execute(
        f"""
        CREATE TABLE app.reviews (
          id             uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id       uuid NOT NULL REFERENCES app.hotels(id),
          booking_id     uuid NOT NULL,
          customer_id    uuid NOT NULL,
          reviewer_name  text NOT NULL CHECK (length(reviewer_name) BETWEEN 1 AND 60),
          stayed_on      date NOT NULL,
          overall        smallint NOT NULL CHECK (overall BETWEEN 1 AND 10),
          {scores},
          title          text CHECK (length(title) <= 120),
          body           text CHECK (length(body) <= 4000),
          status         text NOT NULL DEFAULT 'published' CHECK (status IN ('published','hidden')),
          hidden_reason  text CHECK (length(hidden_reason) <= 500),
          response       text CHECK (length(response) <= 2000),
          response_at    timestamptz,
          response_by    uuid REFERENCES app.users(id),
          created_at     timestamptz NOT NULL DEFAULT now(),
          updated_at     timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          UNIQUE (booking_id),
          FOREIGN KEY (hotel_id, booking_id) REFERENCES app.bookings(hotel_id, id)
        );
        CREATE INDEX reviews_published ON app.reviews (hotel_id, created_at DESC) WHERE status = 'published';

        CREATE TABLE app.review_reports (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          review_id     uuid NOT NULL,
          reporter_kind text NOT NULL CHECK (reporter_kind IN ('customer','public','property')),
          reason        text NOT NULL CHECK (reason IN ('offensive','false','personal_data','spam','not_a_guest','other')),
          note          text CHECK (length(note) <= 1000),
          created_at    timestamptz NOT NULL DEFAULT now(),
          resolved_at   timestamptz,
          resolved_by   uuid REFERENCES app.users(id),
          outcome       text CHECK (outcome IN ('kept','hidden')),
          FOREIGN KEY (hotel_id, review_id) REFERENCES app.reviews(hotel_id, id)
        );
        CREATE INDEX review_reports_open ON app.review_reports (created_at) WHERE resolved_at IS NULL;

        CREATE SEQUENCE app.support_ticket_seq;
        CREATE TABLE app.support_tickets (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          number           text NOT NULL UNIQUE DEFAULT ('T-' || lpad(nextval('app.support_ticket_seq')::text, 6, '0')),
          requester_kind   text NOT NULL CHECK (requester_kind IN ('customer','property')),
          customer_id      uuid REFERENCES app.customers(id),
          property_id      uuid REFERENCES app.hotels(id),
          requester_user   uuid REFERENCES app.users(id),
          category         text NOT NULL CHECK (category IN ('complaint','booking_dispute','payment_dispute',
                             'refund_request','verification','property_complaint','general')),
          subject          text NOT NULL CHECK (length(subject) BETWEEN 3 AND 160),
          booking_reference text CHECK (booking_reference ~ '^DY[0-9A-HJKMNP-TV-Z]{{8}}$'),
          status           text NOT NULL DEFAULT 'open' CHECK (status IN ('open','waiting_on_requester','waiting_on_property',
                             'resolved','closed')),
          priority         text NOT NULL DEFAULT 'normal' CHECK (priority IN ('low','normal','high','urgent')),
          assigned_to      uuid REFERENCES app.users(id),
          created_at       timestamptz NOT NULL DEFAULT now(),
          updated_at       timestamptz NOT NULL DEFAULT now(),
          resolved_at      timestamptz,
          CHECK ((requester_kind = 'customer') = (customer_id IS NOT NULL)),
          CHECK (requester_kind = 'customer' OR property_id IS NOT NULL)
        );
        CREATE INDEX support_tickets_queue ON app.support_tickets (status, priority, created_at);
        CREATE INDEX support_tickets_customer ON app.support_tickets (customer_id) WHERE customer_id IS NOT NULL;
        CREATE INDEX support_tickets_property ON app.support_tickets (property_id) WHERE property_id IS NOT NULL;

        CREATE TABLE app.support_messages (
          id           uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          ticket_id    uuid NOT NULL REFERENCES app.support_tickets(id),
          author_kind  text NOT NULL CHECK (author_kind IN ('customer','property','staff')),
          author_id    uuid,
          author_name  text NOT NULL CHECK (length(author_name) BETWEEN 1 AND 120),
          body         text NOT NULL CHECK (length(body) BETWEEN 1 AND 5000),
          internal     boolean NOT NULL DEFAULT false,
          created_at   timestamptz NOT NULL DEFAULT now(),
          CHECK (NOT internal OR author_kind = 'staff')
        );
        CREATE INDEX support_messages_ticket ON app.support_messages (ticket_id, created_at);

        -- How travellers and properties rate Diyneco itself (owner's request, D109).
        CREATE TABLE app.platform_feedback (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          source        text NOT NULL CHECK (source IN ('customer','property','visitor')),
          customer_id   uuid REFERENCES app.customers(id),
          property_id   uuid REFERENCES app.hotels(id),
          user_id       uuid REFERENCES app.users(id),
          rating        smallint NOT NULL CHECK (rating BETWEEN 1 AND 5),
          topic         text NOT NULL DEFAULT 'general' CHECK (topic IN ('general','search','booking','account',
                          'property_app','verification','support')),
          comment       text CHECK (length(comment) <= 2000),
          page          text CHECK (length(page) <= 200),
          created_at    timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX platform_feedback_recent ON app.platform_feedback (created_at DESC);

        ALTER TABLE app.customers
          ADD COLUMN notify_reminders       boolean NOT NULL DEFAULT true,
          ADD COLUMN notify_review_requests boolean NOT NULL DEFAULT true;
        ALTER TABLE app.listing_properties
          ADD COLUMN rating_x10    smallint CHECK (rating_x10 BETWEEN 10 AND 100),
          ADD COLUMN review_count  integer NOT NULL DEFAULT 0;

        -- Open review reports across properties for the moderation queue (ids and reasons only).
        CREATE FUNCTION app.admin_open_review_reports()
        RETURNS TABLE (report_id uuid, hotel_id uuid, review_id uuid, reason text, reporter_kind text, created_at timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT r.id, r.hotel_id, r.review_id, r.reason, r.reporter_kind, r.created_at
          FROM app.review_reports r WHERE r.resolved_at IS NULL ORDER BY r.created_at
        $$;
        REVOKE ALL ON FUNCTION app.admin_open_review_reports() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.admin_open_review_reports() TO diyneco_api;
        """
    )
    h.tenant_rls("reviews")
    h.tenant_rls("review_reports")
    h.updated_at("reviews")
    h.mutable("reviews")
    h.mutable("review_reports")
    h.updated_at("support_tickets")
    h.mutable("support_tickets")
    h.append_only("support_messages")
    h.append_only("platform_feedback")
    op.execute("GRANT USAGE ON SEQUENCE app.support_ticket_seq TO diyneco_api")


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("reviews", "support_tickets")
    op.execute(
        """
        DROP FUNCTION app.admin_open_review_reports();
        ALTER TABLE app.listing_properties DROP COLUMN rating_x10, DROP COLUMN review_count;
        ALTER TABLE app.customers DROP COLUMN notify_reminders, DROP COLUMN notify_review_requests;
        """
    )
    h.drop_tables("platform_feedback", "support_messages", "support_tickets", "review_reports", "reviews")
    op.execute("DROP SEQUENCE IF EXISTS app.support_ticket_seq")
