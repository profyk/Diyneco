"""staff roles: more Diyneco staff roles, read-only billing and the platform audit trail

DECISIONS D127.
- platform.billing.read sees invoices, payments, plans and commission without changing them;
  platform.audit.read sees what Diyneco staff did. Finance, compliance and audit roles get
  what their work needs; six narrower roles are added.
- Owner-only permissions (staff accounts, company and tax details) can be granted to no other
  role: a trigger on role_permissions refuses it whatever the path.
- app.admin_staff_audit returns the actions of Diyneco staff only (never hotel staff or
  travellers), without IP addresses.

Revision ID: 0057
Revises: 0056
Create Date: 2026-12-27 13:00
"""

from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None

AUDIT_FN = "app.admin_staff_audit(bigint, text, uuid, int)"
ROLES = {
    "platform_billing_manager": "Billing Manager",
    "platform_customer_success": "Customer Success Manager",
    "platform_sales": "Sales",
    "platform_country_manager": "Country Manager",
    "platform_legal_officer": "Legal Officer",
    "platform_technical_operator": "Technical Operator",
}
GRANTS = {
    "platform_super_admin": ("platform.billing.read", "platform.audit.read"),
    "platform_finance_admin": ("platform.billing.read",),
    "platform_auditor": ("platform.billing.read", "platform.audit.read"),
    "platform_compliance_officer": ("platform.audit.read",),
    "platform_billing_manager": (
        "platform.metrics",
        "platform.tenants.read",
        "platform.billing.read",
        "platform.billing.manage",
    ),
    "platform_customer_success": (
        "platform.metrics",
        "platform.tenants.read",
        "platform.tenants.manage",
        "platform.support",
    ),
    "platform_sales": ("platform.metrics", "platform.tenants.read", "platform.leads.read"),
    "platform_country_manager": ("platform.metrics", "platform.tenants.read", "platform.countries.manage"),
    "platform_legal_officer": ("platform.legal.manage",),
    "platform_technical_operator": ("platform.metrics", "platform.flags.manage"),
}


def upgrade() -> None:
    op.execute(
        """
        INSERT INTO app.permissions (code, scope, description, sensitive) VALUES
          ('platform.billing.read', 'platform', 'View invoices, payments, plans and commission', false),
          ('platform.audit.read', 'platform', 'View what Diyneco staff did', true);
        """
    )
    for code, name in ROLES.items():
        op.execute(f"INSERT INTO app.roles (hotel_id, code, name, is_system) VALUES (NULL, '{code}', '{name}', true)")
    for role, perms in GRANTS.items():
        for perm in perms:
            op.execute(
                "INSERT INTO app.role_permissions (role_id, permission_code) "
                f"SELECT id, '{perm}' FROM app.roles WHERE hotel_id IS NULL AND code = '{role}'"
            )
    op.execute(
        """
        CREATE FUNCTION app.owner_only_permissions() RETURNS trigger
        LANGUAGE plpgsql SET search_path = app, extensions, pg_temp AS $$
        BEGIN
          IF NEW.permission_code IN ('platform.staff.manage', 'platform.company.manage')
             AND NOT EXISTS (
               SELECT 1 FROM app.roles
               WHERE id = NEW.role_id AND hotel_id IS NULL AND code = 'platform_super_admin'
             ) THEN
            RAISE EXCEPTION 'only the owner holds %', NEW.permission_code USING ERRCODE = 'check_violation';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER role_permissions_owner_only
          BEFORE INSERT OR UPDATE ON app.role_permissions
          FOR EACH ROW EXECUTE FUNCTION app.owner_only_permissions();

        CREATE FUNCTION app.admin_staff_audit(
          p_before bigint, p_action text, p_actor uuid, p_limit int
        )
        RETURNS TABLE (
          id bigint, created_at timestamptz, actor_id uuid, actor_label text, action text,
          entity_type text, entity_id uuid, hotel_id uuid, hotel_name text, reason text, details jsonb
        )
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT a.id, a.created_at, a.actor_id, a.actor_label, a.action, a.entity_type, a.entity_id,
                 a.hotel_id, h.name, a.reason, a.new_value
          FROM app.audit_logs a LEFT JOIN app.hotels h ON h.id = a.hotel_id
          WHERE (a.actor_id IN (SELECT u.id FROM app.users u WHERE u.is_platform)
                 OR (a.hotel_id IS NULL AND a.action LIKE 'platform.%'))
            AND (p_before IS NULL OR a.id < p_before)
            AND (p_action IS NULL OR starts_with(a.action, p_action))
            AND (p_actor IS NULL OR a.actor_id = p_actor)
          ORDER BY a.id DESC
          LIMIT least(greatest(p_limit, 1), 200)
        $$;
        REVOKE ALL ON FUNCTION app.owner_only_permissions() FROM PUBLIC;
        """
    )
    op.execute(f"REVOKE ALL ON FUNCTION {AUDIT_FN} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {AUDIT_FN} TO diyneco_api, diyneco_platform")


def downgrade() -> None:
    op.execute(f"DROP FUNCTION {AUDIT_FN}")
    op.execute("DROP TRIGGER role_permissions_owner_only ON app.role_permissions")
    op.execute("DROP FUNCTION app.owner_only_permissions()")
    codes = ", ".join(f"'{c}'" for c in ROLES)
    # Refused by the foreign key while someone still holds one of these roles.
    op.execute(
        "DELETE FROM app.role_permissions WHERE permission_code IN ('platform.billing.read', 'platform.audit.read') "
        f"OR role_id IN (SELECT id FROM app.roles WHERE hotel_id IS NULL AND code IN ({codes}))"
    )
    op.execute(f"DELETE FROM app.roles WHERE hotel_id IS NULL AND code IN ({codes})")
    op.execute("DELETE FROM app.permissions WHERE code IN ('platform.billing.read', 'platform.audit.read')")
