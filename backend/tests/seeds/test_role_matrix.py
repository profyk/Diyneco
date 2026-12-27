"""The seeded role matrix must match the security spec exactly.

role_matrix_spec.md is the spec's table copied verbatim; this test parses it independently of
the migration that seeds it, so a transcription mistake in either place fails here."""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text

COLUMNS = {
    "Own": "hotel_owner",
    "Adm": "hotel_admin",
    "GM": "general_manager",
    "RM": "reception_manager",
    "Rec": "receptionist",
    "Fin": "finance_manager",
    "KM": "kitchen_manager",
    "KS": "kitchen_staff",
    "SM": "room_service_manager",
    "SS": "room_service_staff",
    "RsM": "restaurant_manager",
    "Wtr": "waiter",
    "Bar": "bartender",
}


def parse_spec() -> tuple[dict[str, set[str]], set[str]]:
    lines = [
        line
        for line in (Path(__file__).parent / "role_matrix_spec.md").read_text(encoding="utf-8").splitlines()
        if line.startswith("|")
    ]
    header = [c.strip() for c in lines[0].strip("|").split("|")]
    roles = [COLUMNS[h] for h in header[1:]]
    grants: dict[str, set[str]] = {r: set() for r in roles}
    sensitive: set[str] = set()
    for line in lines[2:]:
        cells = [c.strip() for c in line.strip("|").split("|")]
        code = cells[0].split("`")[1]
        if "†" in cells[0]:
            sensitive.add(code)
        for role, cell in zip(roles, cells[1:], strict=True):
            if cell == "●":
                grants[role].add(code)
            else:
                assert cell == "", f"unexpected cell {cell!r} for {code}/{role}"
    return grants, sensitive


async def test_seeded_hotel_roles_match_the_security_spec(owner_engine):
    spec, spec_sensitive = parse_spec()
    async with owner_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT r.code, rp.permission_code FROM app.roles r "
                    "JOIN app.role_permissions rp ON rp.role_id = r.id WHERE r.hotel_id IS NULL"
                )
            )
        ).all()
        perms = (await conn.execute(text("SELECT code, scope, sensitive FROM app.permissions"))).all()
    seeded: dict[str, set[str]] = {}
    for role, perm in rows:
        seeded.setdefault(role, set()).add(perm)
    for role, expected in spec.items():
        assert seeded.get(role, set()) == expected, (
            f"{role}: missing {sorted(expected - seeded.get(role, set()))}, "
            f"extra {sorted(seeded.get(role, set()) - expected)}"
        )
    hotel_perms = {p.code for p in perms if p.scope == "hotel"}
    assert hotel_perms == set().union(*spec.values())
    assert (
        len(hotel_perms) == 62
    )  # requests.view and requests.update (D93), listing.manage (D99), reservations and outlets (D115), service and stock (D117)
    assert {p.code for p in perms if p.sensitive and p.scope == "hotel"} == spec_sensitive


async def test_platform_roles(owner_engine):
    async with owner_engine.connect() as conn:
        rows = (
            await conn.execute(
                text(
                    "SELECT r.code, rp.permission_code FROM app.roles r JOIN app.role_permissions rp ON rp.role_id = r.id "
                    "WHERE r.code LIKE 'platform_%'"
                )
            )
        ).all()
    roles: dict[str, set[str]] = {}
    for role, perm in rows:
        roles.setdefault(role, set()).add(perm)
    assert roles["platform_support"] == {
        "platform.metrics",
        "platform.tenants.read",
        "platform.support",
        "platform.verification.read",  # D99
    }
    assert roles["platform_super_admin"] == {
        "platform.metrics",
        "platform.tenants.read",
        "platform.tenants.manage",
        "platform.billing.manage",
        "platform.flags.manage",
        "platform.support",
        "platform.legal.manage",  # D70; Super Admin holds every platform.* permission
        "platform.staff.manage",  # D71
        "platform.company.manage",  # D72
        "platform.website.manage",  # D83
        "platform.leads.read",  # D83
        "platform.countries.manage",  # D84
        "platform.verification.read",  # D99
        "platform.verification.decide",
        "platform.listings.moderate",
        "platform.billing.read",  # D127
        "platform.audit.read",
    }
    assert roles["platform_website_editor"] == {"platform.website.manage", "platform.leads.read"}
    # Marketplace verification desk (D99): least privilege per role.
    assert roles["platform_verification_officer"] == {
        "platform.tenants.read",
        "platform.verification.read",
        "platform.verification.decide",
    }
    assert roles["platform_content_moderator"] == {"platform.verification.read", "platform.listings.moderate"}
    assert roles["platform_auditor"] == {
        "platform.metrics",
        "platform.tenants.read",
        "platform.verification.read",
        "platform.billing.read",
        "platform.audit.read",
    }
    # Narrower roles and read-only billing (D127).
    assert roles["platform_finance_admin"] == {
        "platform.metrics",
        "platform.tenants.read",
        "platform.billing.read",
    }
    assert roles["platform_billing_manager"] == roles["platform_finance_admin"] | {"platform.billing.manage"}
    assert roles["platform_customer_success"] == {
        "platform.metrics",
        "platform.tenants.read",
        "platform.tenants.manage",
        "platform.support",
    }
    assert roles["platform_sales"] == {"platform.metrics", "platform.tenants.read", "platform.leads.read"}
    assert roles["platform_country_manager"] == {
        "platform.metrics",
        "platform.tenants.read",
        "platform.countries.manage",
    }
    assert roles["platform_legal_officer"] == {"platform.legal.manage"}
    assert roles["platform_technical_operator"] == {"platform.metrics", "platform.flags.manage"}
    # Staff accounts and company details stay with the owner.
    for role, perms in roles.items():
        if role != "platform_super_admin":
            assert not perms & {"platform.staff.manage", "platform.company.manage"}, role
    assert "platform.verification.decide" not in roles["platform_compliance_officer"]
    assert "platform.verification.decide" not in roles["platform_finance_admin"]
    # Neither platform role holds any hotel permission.
    assert all(p.startswith("platform.") for perms in roles.values() for p in perms)


async def test_catalogue_seeds(owner_engine):
    async with owner_engine.connect() as conn:
        plans = (
            await conn.execute(
                # Other tests may add plans through the admin API; check the seeded ones.
                text(
                    "SELECT p.code, p.status, (SELECT array_agg(x.interval || ':' || x.amount_minor || x.currency) "
                    "FROM app.plan_prices x WHERE x.plan_id = p.id) AS prices FROM app.plans p "
                    "WHERE p.code IN ('starter', 'professional', 'enterprise') ORDER BY p.code"
                )
            )
        ).all()
        cats = (
            await conn.execute(
                text(
                    "SELECT code, revenue_group, is_revenue FROM app.charge_categories WHERE hotel_id IS NULL"
                )
            )
        ).all()
    assert [p.code for p in plans] == ["enterprise", "professional", "starter"]
    # The owner's proposed monthly prices (D74), unpublished until a Super Admin publishes them.
    assert {p.code: (p.status, p.prices) for p in plans} == {
        "starter": ("draft", ["month:49900ZAR"]),
        "professional": ("draft", ["month:99900ZAR"]),
        "enterprise": ("draft", ["month:199900ZAR"]),
    }
    by_code = {c.code: c for c in cats}
    assert by_code["tip"].revenue_group == "tip" and by_code["tip"].is_revenue is False
    assert by_code["payment"].is_revenue is False
    assert {"accommodation", "food", "beverage", "room_service_fee", "laundry", "minibar"} <= set(by_code)
