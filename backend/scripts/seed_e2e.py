"""Browser end-to-end test accounts (development only).

    uv run python scripts/seed_e2e.py > ../packages/e2e/.accounts.json

Creates a fresh Diyneco Super Admin with a confirmed two-step sign-in whose secret is printed,
so a browser test can sign in to the Admin panel on every run, and prints the demo hotel's
receptionist (from seed_dev.py) for the Merchant app. For the subscription journey it adds a
fresh owner (with two-step sign-in) to the demo hotel, puts the demo hotel back on a free trial
(ending any current subscription; nothing is deleted) and publishes a test plan priced in the
database. For the device and staff-code journey (D82) it unpairs the demo hotel's devices and
prints its Hotel ID and a room to set a tablet up in. For the restaurant journey (D116) it lists the
demo hotel on the marketplace and adds a confirmed traveller, and a dish and a drink on
the menu for ordering from a table or a phone (D118, D120). Refuses to run unless
APP_ENV=development. The output holds credentials for local demo accounts only.
"""

from __future__ import annotations

import asyncio
import json
import secrets
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sqlalchemy import insert, select, text, update

from app.core import crypto
from app.core.config import get_settings
from app.core.state import Keyring, keyring_for
from app.db.session import Database
from app.models import tenancy as t
from app.services import mfa
from scripts.seed_dev import DEMO_PASSWORD, DEMO_PIN, HOTELS


async def main() -> int:
    settings = get_settings()
    if settings.app_env != "development" or not settings.migrations_database_url:
        print("Refusing to seed: development only, with MIGRATIONS_DATABASE_URL set.", file=sys.stderr)
        return 1
    url = settings.migrations_database_url.replace("postgresql+psycopg://", "postgresql+asyncpg://")
    db = Database(url, "diyneco-e2e-seed")
    keyring = keyring_for(settings, db)
    email = f"e2e.admin.{secrets.token_hex(4)}@diyneco.example"
    password = f"E2e-Admin-{secrets.token_hex(6)}"
    secret = mfa.new_secret()
    async with db.sessionmaker() as s, s.begin():
        user_id = (
            await s.execute(
                insert(t.User)
                .values(
                    email=email,
                    name="E2E Admin",
                    password_hash=crypto.hash_secret(password),
                    email_verified_at=datetime.now(UTC),
                    is_platform=True,
                )
                .returning(t.User.id)
            )
        ).scalar_one()
        role_id = (
            await s.execute(
                select(t.Role.id).where(t.Role.hotel_id.is_(None), t.Role.code == "platform_super_admin")
            )
        ).scalar_one()
        await s.execute(insert(t.PlatformUserRole).values(user_id=user_id, role_id=role_id))
        await s.execute(
            insert(t.MfaFactor).values(
                user_id=user_id,
                kind="totp",
                confirmed_at=datetime.now(UTC),
                secret_enc=await keyring.encrypt("platform", secret.encode(), f"mfa:{user_id}"),
            )
        )
        owner = await _trial_owner(s, keyring)
        plan = await _published_plan(s)
        devices = await _free_devices(s)
        dining = await _on_the_marketplace(s)
        await _menu(s)
    await db.dispose()
    print(
        json.dumps(
            {
                "admin": {"email": email, "password": password, "totp_secret": secret},
                "receptionist": {"email": "reception@grandexample.example", "password": DEMO_PASSWORD},
                "owner": owner,
                "plan": plan,
                "pin": DEMO_PIN,
                **devices,
                **dining,
            },
            indent=2,
        )
    )
    return 0


async def _trial_owner(s, keyring: Keyring) -> dict[str, str]:  # type: ignore[no-untyped-def]
    hotel_id = (await s.execute(select(t.Hotel.id).where(t.Hotel.slug == HOTELS[0]["slug"]))).scalar_one()
    email = f"e2e.owner.{secrets.token_hex(4)}@diyneco.example"
    password = f"E2e-Owner-{secrets.token_hex(6)}"
    secret = mfa.new_secret()
    user_id = (
        await s.execute(
            insert(t.User)
            .values(
                email=email,
                name="E2E Owner",
                password_hash=crypto.hash_secret(password),
                email_verified_at=datetime.now(UTC),
            )
            .returning(t.User.id)
        )
    ).scalar_one()
    member = (
        await s.execute(
            insert(t.HotelUser)
            .values(hotel_id=hotel_id, user_id=user_id, pin_hash=crypto.hash_secret(DEMO_PIN))
            .returning(t.HotelUser.id)
        )
    ).scalar_one()
    role = (
        await s.execute(select(t.Role.id).where(t.Role.hotel_id.is_(None), t.Role.code == "hotel_owner"))
    ).scalar_one()
    await s.execute(insert(t.UserRole).values(hotel_id=hotel_id, hotel_user_id=member, role_id=role))
    await s.execute(
        insert(t.MfaFactor).values(
            user_id=user_id,
            kind="totp",
            confirmed_at=datetime.now(UTC),
            secret_enc=await keyring.encrypt("platform", secret.encode(), f"mfa:{user_id}"),
        )
    )
    # Back to a free trial: the current subscription ends (kept as history), a new trial starts.
    await s.execute(
        update(t.Subscription)
        .where(
            t.Subscription.hotel_id == hotel_id,
            t.Subscription.status.notin_(("cancelled", "expired")),
        )
        .values(status="cancelled", ended_on=date.today(), cancelled_at=datetime.now(UTC))
    )
    await s.execute(
        insert(t.Subscription).values(
            hotel_id=hotel_id,
            plan_id=None,
            status="trial",
            starts_on=date.today(),
            trial_ends_on=date.today() + timedelta(days=14),
        )
    )
    return {"email": email, "password": password, "totp_secret": secret}


async def _free_devices(s) -> dict[str, str]:  # type: ignore[no-untyped-def]
    """Device set-up and staff-code tests (D82): unpair the demo hotel's devices so every run
    has a free room and stays inside the trial's device limit, and name the room to use."""
    hotel_id, hotel_code = (
        await s.execute(select(t.Hotel.id, t.Hotel.code).where(t.Hotel.slug == HOTELS[0]["slug"]))
    ).one()
    await s.execute(
        text(
            "UPDATE app.devices SET status = 'revoked', revoked_at = now(), credential_hash = NULL "
            "WHERE hotel_id = :h AND status <> 'revoked'"
        ),
        {"h": hotel_id},
    )
    room = (
        await s.execute(
            text(
                "SELECT number FROM app.rooms WHERE hotel_id = :h AND deleted_at IS NULL "
                "ORDER BY length(number), number LIMIT 1"
            ),
            {"h": hotel_id},
        )
    ).scalar_one()
    return {"hotel_code": hotel_code, "room": room, "room_service": "roomservice@grandexample.example"}


async def _on_the_marketplace(s) -> dict[str, object]:  # type: ignore[no-untyped-def]
    """Restaurant journey (D116): the demo hotel's listing as verification would publish it, in a
    live market, and a traveller whose email is confirmed. Clears its earlier test restaurants."""
    hotel_id, name, country = (
        await s.execute(
            select(t.Hotel.id, t.Hotel.name, t.Hotel.country).where(t.Hotel.slug == HOTELS[0]["slug"])
        )
    ).one()
    await s.execute(
        text(
            "INSERT INTO app.markets (country, marketplace_status) VALUES (:c, 'live') "
            "ON CONFLICT (country) DO UPDATE SET marketplace_status = 'live'"
        ),
        {"c": country},
    )
    slug = "e2e-grand-example"
    await s.execute(text("DELETE FROM app.listing_properties WHERE property_id = :h"), {"h": hotel_id})
    await s.execute(
        text(
            "INSERT INTO app.listing_properties (property_id, slug, name, property_type, country, region, "
            "city, latitude, longitude, description, amenities, currency, from_price_minor, "
            "children_allowed, pets_allowed, smoking_allowed, verified_at, search_text) "
            "VALUES (:id, :slug, :name, 'hotel', :c, 'Western Cape', 'Cape Town', -33.92, 18.42, "
            "'Listed for browser tests.', "
            "ARRAY['wifi'], 'ZAR', 150000, true, false, false, now(), lower(:name || ' cape town'))"
        ),
        {"id": hotel_id, "slug": slug, "name": name, "c": country},
    )
    await s.execute(
        text("UPDATE app.outlets SET published = false, deleted_at = now() WHERE hotel_id = :h"),
        {"h": hotel_id},
    )
    email = f"e2e.traveller.{secrets.token_hex(4)}@diyneco.example"
    password = f"E2e-Traveller-{secrets.token_hex(6)}"
    await s.execute(
        text(
            "INSERT INTO app.customers (email, name, password_hash, email_verified_at) "
            "VALUES (:e, 'Lindiwe Traveller', :p, now())"
        ),
        {"e": email, "p": crypto.hash_secret(password)},
    )
    return {"traveller": {"email": email, "password": password}, "slug": slug}


async def _menu(s) -> None:  # type: ignore[no-untyped-def]
    hotel_id = (await s.execute(select(t.Hotel.id).where(t.Hotel.slug == HOTELS[0]["slug"]))).scalar_one()
    for name, section, station, item, price, ingredients in (
        ("E2E Mains", "food", "Main Kitchen", "Garden Burger", 14500, ["beef", "lettuce", "brioche bun"]),
        ("E2E Drinks", "drinks", "Bar", "Rooibos Iced Tea", 4500, ["rooibos", "lemon"]),
    ):
        params = {"h": hotel_id, "c": name, "sec": section, "st": station, "i": item, "p": price}
        await s.execute(
            text(
                "INSERT INTO app.menu_categories (hotel_id, name, section) SELECT :h, :c, :sec WHERE NOT "
                "EXISTS (SELECT 1 FROM app.menu_categories WHERE hotel_id = :h AND name = :c)"
            ),
            params,
        )
        await s.execute(
            text(
                "INSERT INTO app.menu_items (hotel_id, category_id, station_id, name, description, "
                "price_minor, currency, ingredients) SELECT :h, c.id, k.id, :i, 'For browser tests.', :p, "
                "'ZAR', CAST(:g AS text[]) FROM app.menu_categories c, app.kitchen_stations k "
                "WHERE c.hotel_id = :h AND c.name = :c AND k.hotel_id = :h AND k.name = :st AND NOT "
                "EXISTS (SELECT 1 FROM app.menu_items WHERE hotel_id = :h AND name = :i)"
            ),
            {**params, "g": ingredients},
        )


async def _published_plan(s) -> dict[str, str]:  # type: ignore[no-untyped-def]
    code = f"e2e_{secrets.token_hex(4)}"
    name = f"E2E Plan {code[4:]}"
    plan_id = (
        await s.execute(
            insert(t.Plan)
            .values(
                code=code,
                name=name,
                currency="ZAR",
                status="published",
                published_at=datetime.now(UTC),
                display_order=99,
                limits={"rooms": 500, "devices": 500, "staff": 500, "api_keys": 5},
                features={},
            )
            .returning(t.Plan.id)
        )
    ).scalar_one()
    await s.execute(
        text(
            "INSERT INTO app.plan_prices (plan_id, interval, amount_minor, currency, reason) "
            "VALUES (:p, 'month', 49900, 'ZAR', 'E2E price')"
        ),
        {"p": plan_id},
    )
    return {"code": code, "name": name}


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
