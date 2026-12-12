"""listings and verification: the first step of the accommodation marketplace (E1, D99)

Tenant tables (RLS, one hotel):
- business_profiles: the registered business behind a property and the person who represents
  it. The representative's ID number is sealed with the hotel's data key (bytea), never stored
  in clear.
- property_documents: verification evidence in the private documents bucket. Rows are never
  deleted; a replaced document points at its successor. Review fields are written only by
  Diyneco staff.
- verification_cases: the property's verification for the marketplace. One case at a time is
  open; statuses draft, submitted, under_review, more_info_required, approved, rejected,
  suspended, expired.
- verification_checks: one row per check per case (business identity, property existence,
  operating authority, address, contact, legal documents, bank account, listing content,
  physical inspection), each pending, passed, failed or not applicable, with who and when.
- verification_events: append-only history of every move, attributable to a person.
- listing_profiles: the public description, policies, times, amenities and map position.
- property_images: listing photos (the worker makes resized copies, as for menu photos).
- room_types gain description, adult and child capacity, beds, size and a published flag.

Control plane (no hotel, no personal data):
- verification_requirements: the documents asked for, by country and property type.
  South Africa is seeded as a DRAFT list for the owner to confirm (D99).
- listing_properties: the public projection the marketplace reads. A row exists only while the
  property is active, verified, approved and published; the backend writes it.

Platform roles and permissions for the verification desk, and hotel permission listing.manage.

Revision ID: 0039
Revises: 0038
Create Date: 2026-12-12 09:00
"""

from alembic import op

import alembic_helpers as h

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

CASE_STATUSES = (
    "'draft','submitted','under_review','more_info_required','approved','rejected','suspended','expired'"
)
CHECKS = (
    "'business_identity','property_existence','operating_authority','address','contact',"
    "'legal_documents','bank_account','listing_content','physical_inspection'"
)
DOC_KINDS = (
    "'business_registration','operating_authority','proof_of_address','accommodation_licence',"
    "'representative_identity','proof_of_authority','bank_confirmation','tax_registration','other'"
)

# South Africa, draft (D99): owner to confirm with an attorney before launch.
ZA_REQUIREMENTS = [
    ("business_registration", True, "Company or close corporation registration (CIPC)", "Not needed for a sole proprietor."),
    ("representative_identity", True, "ID document or passport of the person who represents the property", None),
    ("proof_of_authority", True, "Proof that this person may act for the business", "A director's resolution, a letter on the business's letterhead or the CIPC director list."),
    ("proof_of_address", True, "Proof of the property's physical address", "A municipal account or utility bill not older than 3 months."),
    ("bank_confirmation", True, "Bank confirmation letter for the account that receives payouts", "Stamped by the bank, not older than 3 months."),
    ("operating_authority", False, "Business licence or zoning approval from the municipality", "Where your municipality requires one."),
    ("accommodation_licence", False, "Tourism Grading Council certificate", "Optional: shown as graded only when it is valid."),
    ("tax_registration", False, "VAT registration certificate", "Only for VAT vendors."),
]

# Zimbabwe, draft (D99, compliance register 9.1): designated tourist facilities register with ZTA.
ZW_REQUIREMENTS = [
    ("business_registration", True, "Certificate of incorporation or business registration", None),
    ("representative_identity", True, "National ID or passport of the person who represents the property", None),
    ("proof_of_authority", True, "Proof that this person may act for the business", None),
    ("accommodation_licence", True, "Zimbabwe Tourism Authority registration certificate", "Designated tourist facilities must be registered with ZTA."),
    ("proof_of_address", True, "Proof of the property's physical address", None),
    ("bank_confirmation", True, "Bank confirmation letter for the account that receives payouts", None),
    ("tax_registration", False, "ZIMRA tax clearance or VAT registration", None),
]

PLATFORM_ROLES = [
    ("platform_operations_admin", "Operations Administrator"),
    ("platform_verification_officer", "Property Verification Officer"),
    ("platform_finance_admin", "Finance Administrator"),
    ("platform_content_moderator", "Content Moderator"),
    ("platform_compliance_officer", "Compliance Officer"),
    ("platform_auditor", "Read-only Auditor"),
]
PLATFORM_PERMISSIONS = [
    ("platform.verification.read", "View verification cases, documents and listings", False),
    ("platform.verification.decide", "Run verification checks, approve, reject and reopen cases", True),
    ("platform.listings.moderate", "Suspend and restore marketplace listings", True),
]
GRANTS = {
    "platform_super_admin": ("platform.verification.read", "platform.verification.decide", "platform.listings.moderate"),
    "platform_operations_admin": (
        "platform.metrics", "platform.tenants.read", "platform.verification.read",
        "platform.verification.decide", "platform.listings.moderate",
    ),
    "platform_verification_officer": ("platform.tenants.read", "platform.verification.read", "platform.verification.decide"),
    "platform_compliance_officer": ("platform.tenants.read", "platform.verification.read", "platform.listings.moderate"),
    "platform_content_moderator": ("platform.verification.read", "platform.listings.moderate"),
    "platform_finance_admin": ("platform.metrics", "platform.tenants.read"),
    "platform_auditor": ("platform.metrics", "platform.tenants.read", "platform.verification.read"),
    "platform_support": ("platform.verification.read",),
}
LISTING_ROLES = "'hotel_owner','hotel_admin','general_manager'"

TENANT_TABLES = (
    "business_profiles",
    "property_documents",
    "verification_cases",
    "verification_checks",
    "verification_events",
    "listing_profiles",
    "property_images",
)


def _q(s: str | None) -> str:
    return "NULL" if s is None else "'" + s.replace("'", "''") + "'"


def upgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    op.execute(
        f"""
        CREATE TABLE app.business_profiles (
          hotel_id              uuid PRIMARY KEY REFERENCES app.hotels(id),
          registered_name       text CHECK (length(registered_name) BETWEEN 2 AND 160),
          trading_name          text CHECK (length(trading_name) BETWEEN 2 AND 160),
          registration_number   text CHECK (length(registration_number) BETWEEN 2 AND 40),
          business_type         text CHECK (business_type IN ('sole_proprietor','partnership','private_company',
                                  'public_company','close_corporation','trust','non_profit','state_owned','other')),
          tax_number            text CHECK (length(tax_number) BETWEEN 2 AND 40),
          business_email        text CHECK (length(business_email) <= 320),
          business_phone        text CHECK (business_phone ~ '^\\+[0-9]{{6,15}}$'),
          rep_name              text CHECK (length(rep_name) BETWEEN 2 AND 120),
          rep_position          text CHECK (length(rep_position) BETWEEN 2 AND 80),
          rep_email             text CHECK (length(rep_email) <= 320),
          rep_phone             text CHECK (rep_phone ~ '^\\+[0-9]{{6,15}}$'),
          rep_id_number_enc     bytea,
          created_at            timestamptz NOT NULL DEFAULT now(),
          updated_at            timestamptz NOT NULL DEFAULT now(),
          version               integer NOT NULL DEFAULT 1
        );

        CREATE TABLE app.verification_requirements (
          id             uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          country        char(2) NOT NULL CHECK (country ~ '^[A-Z]{{2}}$'),
          property_type  text,
          kind           text NOT NULL CHECK (kind IN ({DOC_KINDS})),
          required       boolean NOT NULL,
          label          text NOT NULL CHECK (length(label) BETWEEN 2 AND 160),
          help           text CHECK (length(help) <= 400),
          sort           smallint NOT NULL DEFAULT 0,
          draft          boolean NOT NULL DEFAULT true,
          created_at     timestamptz NOT NULL DEFAULT now()
        );
        CREATE UNIQUE INDEX verification_requirements_one ON app.verification_requirements
          (country, coalesce(property_type, ''), kind);

        CREATE TABLE app.property_documents (
          id             uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id       uuid NOT NULL REFERENCES app.hotels(id),
          kind           text NOT NULL CHECK (kind IN ({DOC_KINDS})),
          path           text NOT NULL,
          file_name      text NOT NULL CHECK (length(file_name) BETWEEN 1 AND 200),
          content_type   text NOT NULL CHECK (content_type IN ('application/pdf','image/jpeg','image/png','image/webp')),
          size_bytes     integer CHECK (size_bytes BETWEEN 1 AND 10485760),
          sha256         text CHECK (sha256 ~ '^[0-9a-f]{{64}}$'),
          state          text NOT NULL DEFAULT 'awaiting_upload'
                         CHECK (state IN ('awaiting_upload','uploaded','refused')),
          refused_reason text,
          scan_status    text NOT NULL DEFAULT 'not_scanned' CHECK (scan_status IN ('not_scanned','clean','infected')),
          review_status  text NOT NULL DEFAULT 'pending' CHECK (review_status IN ('pending','accepted','rejected')),
          review_note    text CHECK (length(review_note) <= 1000),
          reviewed_by    uuid REFERENCES app.users(id),
          reviewed_at    timestamptz,
          expires_on     date,
          replaced_by    uuid,
          uploaded_by    uuid NOT NULL REFERENCES app.users(id),
          created_at     timestamptz NOT NULL DEFAULT now(),
          updated_at     timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          UNIQUE (path),
          FOREIGN KEY (hotel_id, replaced_by) REFERENCES app.property_documents(hotel_id, id)
        );
        CREATE INDEX property_documents_current ON app.property_documents (hotel_id, kind)
          WHERE replaced_by IS NULL;

        CREATE TABLE app.verification_cases (
          id               uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id         uuid NOT NULL REFERENCES app.hotels(id),
          status           text NOT NULL DEFAULT 'draft' CHECK (status IN ({CASE_STATUSES})),
          submitted_at     timestamptz,
          decided_at       timestamptz,
          decided_by       uuid REFERENCES app.users(id),
          decision_reason  text CHECK (length(decision_reason) <= 2000),
          info_requested   text CHECK (length(info_requested) <= 2000),
          assigned_to      uuid REFERENCES app.users(id),
          reverify_on      date,
          created_at       timestamptz NOT NULL DEFAULT now(),
          updated_at       timestamptz NOT NULL DEFAULT now(),
          version          integer NOT NULL DEFAULT 1,
          UNIQUE (hotel_id, id),
          CHECK (status NOT IN ('approved','rejected') OR (decided_by IS NOT NULL AND decided_at IS NOT NULL))
        );
        -- One case in progress at a time; closed cases (rejected, expired) stay as history.
        CREATE UNIQUE INDEX verification_cases_one_open ON app.verification_cases (hotel_id)
          WHERE status NOT IN ('rejected','expired');
        CREATE INDEX verification_cases_queue ON app.verification_cases (status, submitted_at);

        CREATE TABLE app.verification_checks (
          case_id      uuid NOT NULL,
          hotel_id     uuid NOT NULL REFERENCES app.hotels(id),
          code         text NOT NULL CHECK (code IN ({CHECKS})),
          status       text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','passed','failed','not_applicable')),
          note         text CHECK (length(note) <= 1000),
          checked_by   uuid REFERENCES app.users(id),
          checked_at   timestamptz,
          PRIMARY KEY (case_id, code),
          FOREIGN KEY (hotel_id, case_id) REFERENCES app.verification_cases(hotel_id, id),
          CHECK (status = 'pending' OR (checked_by IS NOT NULL AND checked_at IS NOT NULL))
        );

        CREATE TABLE app.verification_events (
          id           uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          case_id      uuid NOT NULL,
          hotel_id     uuid NOT NULL REFERENCES app.hotels(id),
          actor_id     uuid REFERENCES app.users(id),
          actor_kind   text NOT NULL CHECK (actor_kind IN ('hotel','platform','system')),
          action       text NOT NULL CHECK (length(action) BETWEEN 2 AND 60),
          from_status  text,
          to_status    text,
          note         text CHECK (length(note) <= 2000),
          created_at   timestamptz NOT NULL DEFAULT now(),
          FOREIGN KEY (hotel_id, case_id) REFERENCES app.verification_cases(hotel_id, id)
        );
        CREATE INDEX verification_events_case ON app.verification_events (case_id, created_at);

        CREATE TABLE app.listing_profiles (
          hotel_id             uuid PRIMARY KEY REFERENCES app.hotels(id),
          headline             text CHECK (length(headline) BETWEEN 2 AND 120),
          description          text CHECK (length(description) BETWEEN 20 AND 6000),
          amenities            text[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(amenities) <= 80),
          languages            text[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(languages) <= 20),
          check_in_from        time,
          check_in_until       time,
          check_out_until      time,
          house_rules          text CHECK (length(house_rules) <= 4000),
          children_allowed     boolean NOT NULL DEFAULT true,
          pets_allowed         boolean NOT NULL DEFAULT false,
          smoking_allowed      boolean NOT NULL DEFAULT false,
          latitude             double precision CHECK (latitude BETWEEN -90 AND 90),
          longitude            double precision CHECK (longitude BETWEEN -180 AND 180),
          published            boolean NOT NULL DEFAULT false,
          published_at         timestamptz,
          moderation_status    text NOT NULL DEFAULT 'clear' CHECK (moderation_status IN ('clear','suspended')),
          moderation_reason    text CHECK (length(moderation_reason) <= 1000),
          created_at           timestamptz NOT NULL DEFAULT now(),
          updated_at           timestamptz NOT NULL DEFAULT now(),
          version              integer NOT NULL DEFAULT 1,
          CHECK ((latitude IS NULL) = (longitude IS NULL))
        );

        CREATE TABLE app.property_images (
          id            uuid PRIMARY KEY DEFAULT app.uuid_v7(),
          hotel_id      uuid NOT NULL REFERENCES app.hotels(id),
          room_type_id  uuid,
          path          text NOT NULL UNIQUE,
          variants      jsonb,
          caption       text CHECK (length(caption) <= 160),
          area          text NOT NULL DEFAULT 'property' CHECK (area IN ('property','room','bathroom','dining',
                          'pool','outside','reception','facilities','view','other')),
          sort          integer NOT NULL DEFAULT 0,
          created_by    uuid NOT NULL REFERENCES app.users(id),
          created_at    timestamptz NOT NULL DEFAULT now(),
          updated_at    timestamptz NOT NULL DEFAULT now(),
          UNIQUE (hotel_id, id),
          FOREIGN KEY (hotel_id, room_type_id) REFERENCES app.room_types(hotel_id, id)
        );
        CREATE INDEX property_images_order ON app.property_images (hotel_id, room_type_id, sort);

        ALTER TABLE app.room_types
          ADD COLUMN description   text CHECK (length(description) <= 2000),
          ADD COLUMN max_adults    smallint CHECK (max_adults BETWEEN 1 AND 20),
          ADD COLUMN max_children  smallint NOT NULL DEFAULT 0 CHECK (max_children BETWEEN 0 AND 20),
          ADD COLUMN beds          jsonb NOT NULL DEFAULT '[]',
          ADD COLUMN size_m2       smallint CHECK (size_m2 BETWEEN 4 AND 2000),
          ADD COLUMN listed        boolean NOT NULL DEFAULT false;

        -- The public projection. No hotel_id column on purpose: it holds only published,
        -- public facts, readable by the marketplace without a tenant.
        CREATE TABLE app.listing_properties (
          property_id      uuid PRIMARY KEY REFERENCES app.hotels(id),
          slug             text NOT NULL UNIQUE,
          name             text NOT NULL,
          -- The supplier's identity, which ECTA s43 requires an online seller to show.
          legal_name           text,
          registration_number  text,
          phone                text,
          email                text,
          property_type    text,
          country          char(2) NOT NULL,
          region           text,
          city             text,
          suburb           text,
          address_line     text,
          latitude         double precision,
          longitude        double precision,
          headline         text,
          description      text NOT NULL,
          amenities        text[] NOT NULL DEFAULT '{{}}',
          currency         char(3) NOT NULL,
          from_price_minor bigint CHECK (from_price_minor >= 0),
          check_in_from    time,
          check_out_until  time,
          house_rules      text,
          children_allowed boolean NOT NULL,
          pets_allowed     boolean NOT NULL,
          smoking_allowed  boolean NOT NULL,
          images           jsonb NOT NULL DEFAULT '[]',
          room_types       jsonb NOT NULL DEFAULT '[]',
          verified_at      timestamptz NOT NULL,
          inspected        boolean NOT NULL DEFAULT false,  -- only after a real physical inspection
          search_text      text NOT NULL,
          updated_at       timestamptz NOT NULL DEFAULT now()
        );
        CREATE INDEX listing_properties_place ON app.listing_properties (country, region, city);
        CREATE INDEX listing_properties_text ON app.listing_properties USING gin (search_text extensions.gin_trgm_ops);

        INSERT INTO app.permissions (code, scope, description, sensitive) VALUES
          ('listing.manage', 'hotel', 'Edit the marketplace listing and submit the property for verification', false);
        INSERT INTO app.role_permissions (role_id, permission_code)
          SELECT r.id, 'listing.manage' FROM app.roles r WHERE r.hotel_id IS NULL AND r.code IN ({LISTING_ROLES});
        """
    )
    op.execute(
        "INSERT INTO app.permissions (code, scope, description, sensitive) VALUES "
        + ", ".join(f"({_q(c)}, 'platform', {_q(d)}, {str(s).lower()})" for c, d, s in PLATFORM_PERMISSIONS)
    )
    op.execute(
        "INSERT INTO app.roles (code, name, is_system) VALUES "
        + ", ".join(f"({_q(c)}, {_q(n)}, true)" for c, n in PLATFORM_ROLES)
    )
    for role, perms in GRANTS.items():
        op.execute(
            "INSERT INTO app.role_permissions (role_id, permission_code) "
            f"SELECT r.id, p.code FROM app.roles r CROSS JOIN (VALUES {', '.join(f'({_q(p)})' for p in perms)}) "
            f"AS p(code) WHERE r.hotel_id IS NULL AND r.code = {_q(role)} ON CONFLICT DO NOTHING"
        )
    op.execute(
        "INSERT INTO app.verification_requirements (country, kind, required, label, help, sort) VALUES "
        + ", ".join(
            f"('ZA', {_q(k)}, {str(r).lower()}, {_q(label)}, {_q(help_)}, {i})"
            for i, (k, r, label, help_) in enumerate(ZA_REQUIREMENTS)
        )
    )
    op.execute(
        "INSERT INTO app.verification_requirements (country, kind, required, label, help, sort) VALUES "
        + ", ".join(
            f"('ZW', {_q(k)}, {str(r).lower()}, {_q(label)}, {_q(help_)}, {i})"
            for i, (k, r, label, help_) in enumerate(ZW_REQUIREMENTS)
        )
    )

    for t in TENANT_TABLES:
        h.tenant_rls(t)
    for t in ("business_profiles", "property_documents", "verification_cases", "listing_profiles", "property_images"):
        h.updated_at(t)
        h.mutable(t)
    h.mutable("verification_checks")
    h.append_only("verification_events")
    op.execute("GRANT DELETE ON app.property_images TO diyneco_api")
    # Control plane: the API maintains the projection; requirements are edited in the admin panel.
    h.mutable("listing_properties")
    h.mutable("verification_requirements")
    op.execute("GRANT DELETE ON app.listing_properties TO diyneco_api, diyneco_worker")
    op.execute("GRANT DELETE ON app.verification_requirements TO diyneco_api")

    # Diyneco staff see the verification queue across hotels through one narrow definer.
    op.execute(
        """
        CREATE FUNCTION app.admin_verification_queue()
        RETURNS TABLE (case_id uuid, hotel_id uuid, hotel_name text, hotel_code text, country char(2),
                       property_type text, status text, submitted_at timestamptz, updated_at timestamptz,
                       assigned_to uuid, checks_passed bigint, checks_total bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = app, extensions, pg_temp AS $$
          SELECT c.id, h.id, h.name, h.code, h.country, h.property_type, c.status, c.submitted_at,
                 c.updated_at, c.assigned_to,
                 (SELECT count(*) FROM app.verification_checks k WHERE k.case_id = c.id AND k.status IN ('passed','not_applicable')),
                 (SELECT count(*) FROM app.verification_checks k WHERE k.case_id = c.id)
          FROM app.verification_cases c JOIN app.hotels h ON h.id = c.hotel_id
          WHERE c.status <> 'draft'
        $$;
        REVOKE ALL ON FUNCTION app.admin_verification_queue() FROM PUBLIC;
        GRANT EXECUTE ON FUNCTION app.admin_verification_queue() TO diyneco_api, diyneco_worker;
        """
    )


def downgrade() -> None:
    op.execute("SET LOCAL lock_timeout = '3s'")
    h.refuse_if_data("verification_cases", "property_documents", "listing_properties")
    op.execute(
        """
        DROP FUNCTION app.admin_verification_queue();
        DELETE FROM app.role_permissions WHERE permission_code IN
          ('listing.manage','platform.verification.read','platform.verification.decide','platform.listings.moderate');
        DELETE FROM app.permissions WHERE code IN
          ('listing.manage','platform.verification.read','platform.verification.decide','platform.listings.moderate');
        DELETE FROM app.role_permissions WHERE role_id IN (SELECT id FROM app.roles WHERE hotel_id IS NULL AND code IN
          ('platform_operations_admin','platform_verification_officer','platform_finance_admin',
           'platform_content_moderator','platform_compliance_officer','platform_auditor'));
        DELETE FROM app.roles WHERE hotel_id IS NULL AND code IN
          ('platform_operations_admin','platform_verification_officer','platform_finance_admin',
           'platform_content_moderator','platform_compliance_officer','platform_auditor');
        ALTER TABLE app.room_types DROP COLUMN description, DROP COLUMN max_adults, DROP COLUMN max_children,
          DROP COLUMN beds, DROP COLUMN size_m2, DROP COLUMN listed;
        """
    )
    h.drop_tables(
        "listing_properties",
        "property_images",
        "listing_profiles",
        "verification_events",
        "verification_checks",
        "verification_cases",
        "property_documents",
        "verification_requirements",
        "business_profiles",
    )
