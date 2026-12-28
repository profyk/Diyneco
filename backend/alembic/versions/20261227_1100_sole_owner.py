"""sole owner: only one account can ever hold the Super Admin role

DECISIONS D126 (owner's instruction: "only me can be owner"). A unique index over the Super
Admin role's rows in platform_user_roles refuses a second holder whatever the path: the API, a
script or plain SQL, and whatever the account's status. With the rule that the platform keeps
at least one active Super Admin (0024), there is always exactly one owner. Handing the platform
over is a deliberate change of both rows in one transaction by whoever operates the database.

The migration refuses to run while several accounts hold the role: which one is the owner is a
person's decision, never a guess.

Revision ID: 0056
Revises: 0055
Create Date: 2026-12-27 11:00
"""

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None

# As in 0024, but only a role the account already has is skipped: with a bare ON CONFLICT the
# sole-owner index would turn a second Super Admin into a silent no-op instead of an error.
SET_ROLES = """
    CREATE OR REPLACE FUNCTION app.admin_set_platform_roles(p_user uuid, p_roles text[]) RETURNS void
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
    DECLARE
      wanted uuid[];
    BEGIN
      IF NOT EXISTS (SELECT 1 FROM app.users WHERE id = p_user AND is_platform) THEN
        RAISE EXCEPTION 'not a platform account' USING ERRCODE = 'no_data_found';
      END IF;
      SELECT coalesce(array_agg(id), '{}') INTO wanted FROM app.roles
        WHERE hotel_id IS NULL AND code LIKE 'platform\\_%' AND code = ANY (p_roles);
      IF cardinality(wanted) <> (SELECT count(DISTINCT x) FROM unnest(p_roles) x) THEN
        RAISE EXCEPTION 'unknown platform role' USING ERRCODE = 'invalid_parameter_value';
      END IF;
      DELETE FROM app.platform_user_roles WHERE user_id = p_user AND NOT (role_id = ANY (wanted));
      INSERT INTO app.platform_user_roles (user_id, role_id)
        SELECT p_user, unnest(wanted) ON CONFLICT %s DO NOTHING;
    END $$;
"""


def upgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE
          owner_role uuid;
          holders int;
        BEGIN
          SELECT id INTO STRICT owner_role FROM app.roles
            WHERE hotel_id IS NULL AND code = 'platform_super_admin';
          SELECT count(*) INTO holders FROM app.platform_user_roles WHERE role_id = owner_role;
          IF holders > 1 THEN
            RAISE EXCEPTION '% accounts hold the Super Admin role; take it from all but the owner first', holders;
          END IF;
          -- An index predicate cannot look the role up, so its id is written into it.
          EXECUTE format(
            'CREATE UNIQUE INDEX platform_sole_owner ON app.platform_user_roles (role_id) WHERE role_id = %L::uuid',
            owner_role
          );
        END $$;
        """
    )
    op.execute(SET_ROLES.replace("%s", "(user_id, role_id)"))


def downgrade() -> None:
    op.execute(SET_ROLES.replace("%s ", ""))
    op.execute("DROP INDEX app.platform_sole_owner")
