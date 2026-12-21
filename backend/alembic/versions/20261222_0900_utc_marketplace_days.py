"""marketplace figures count days in UTC, whatever the session's time zone (D114)

app.admin_marketplace_facts counted bookings by created_at::date, which depends on the
database session's time zone (UTC on Supabase, local time elsewhere), so the same request
could give different figures. Diyneco-wide figures span every country, so they use UTC.

Revision ID: 0049
Revises: 0048
Create Date: 2026-12-22 09:00
"""

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

UTC_DAYS = """
        CREATE OR REPLACE FUNCTION app.admin_marketplace_facts(p_from date, p_to date)
        RETURNS TABLE (currency char(3), bookings bigint, cancelled bigint, no_shows bigint,
                       gross_minor bigint, commission_minor bigint, stays_completed bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT b.currency,
                 count(*) FILTER (WHERE b.status IN ('confirmed','completed','cancelled','no_show')),
                 count(*) FILTER (WHERE b.status = 'cancelled'),
                 count(*) FILTER (WHERE b.status = 'no_show'),
                 coalesce(sum(b.total_minor) FILTER (WHERE b.status IN ('confirmed','completed')), 0)::bigint,
                 coalesce((SELECT sum(CASE WHEN e.kind = 'accrual' THEN e.commission_minor ELSE -e.commission_minor END)
                           FROM app.commission_entries e
                           WHERE e.currency = b.currency AND e.business_date BETWEEN p_from AND p_to), 0)::bigint,
                 (SELECT count(*) FROM app.commission_entries e
                  WHERE e.currency = b.currency AND e.kind = 'accrual' AND e.business_date BETWEEN p_from AND p_to)
          FROM app.bookings b
          WHERE b.channel = 'marketplace' AND (b.created_at AT TIME ZONE 'UTC')::date BETWEEN p_from AND p_to
          GROUP BY b.currency
        $$;
"""

SESSION_DAYS = """
        CREATE OR REPLACE FUNCTION app.admin_marketplace_facts(p_from date, p_to date)
        RETURNS TABLE (currency char(3), bookings bigint, cancelled bigint, no_shows bigint,
                       gross_minor bigint, commission_minor bigint, stays_completed bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT b.currency,
                 count(*) FILTER (WHERE b.status IN ('confirmed','completed','cancelled','no_show')),
                 count(*) FILTER (WHERE b.status = 'cancelled'),
                 count(*) FILTER (WHERE b.status = 'no_show'),
                 coalesce(sum(b.total_minor) FILTER (WHERE b.status IN ('confirmed','completed')), 0)::bigint,
                 coalesce((SELECT sum(CASE WHEN e.kind = 'accrual' THEN e.commission_minor ELSE -e.commission_minor END)
                           FROM app.commission_entries e
                           WHERE e.currency = b.currency AND e.business_date BETWEEN p_from AND p_to), 0)::bigint,
                 (SELECT count(*) FROM app.commission_entries e
                  WHERE e.currency = b.currency AND e.kind = 'accrual' AND e.business_date BETWEEN p_from AND p_to)
          FROM app.bookings b
          WHERE b.channel = 'marketplace' AND b.created_at::date BETWEEN p_from AND p_to
          GROUP BY b.currency
        $$;
"""


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(UTC_DAYS)


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(SESSION_DAYS)
