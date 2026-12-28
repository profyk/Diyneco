"""FastAPI app factory."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from app.api.deps import reject_card_data, reject_unknown_query
from app.api.v1 import (
    admin,
    auth,
    billing,
    bookings,
    care,
    commission,
    company,
    countries,
    dev_storage,
    devices,
    gratuity,
    guest,
    guest_phones,
    health,
    hotel,
    inventory,
    kitchen,
    legal,
    listing,
    marketplace,
    menu,
    online_payments,
    orders,
    plans,
    platform_staff,
    properties,
    reports,
    requests,
    reservations,
    restaurant,
    restaurant_service,
    room_service,
    rooms,
    site,
    staff,
    stays,
    stock,
    sub_invoices,
    sub_payments,
    table_orders,
    traveller_push,
)
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.jwt import JwtKeys
from app.core.logging import configure_logging
from app.core.middleware import (
    BodyLimitMiddleware,
    CompressMiddleware,
    RequestContextMiddleware,
    UnexpectedErrorMiddleware,
)
from app.core.monitoring import init_monitoring
from app.core.ratelimit import build_rate_limiter
from app.core.state import AppState, keyring_for
from app.db.session import Database
from app.integrations.storage import LocalStorage, build_storage
from app.notifications.email import EmailProvider, Mailer, build_email_provider
from app.realtime.gateway import Hub, serve
from app.services.idempotency import IdempotentReplay, replay_response

API_PREFIX = "/api/v1"


def build_state(settings: Settings, email_provider: EmailProvider | None = None) -> AppState:
    db = Database(
        settings.database_url,
        "diyneco-api",
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    if email_provider is None:
        email_provider = build_email_provider(
            settings.email_provider,
            smtp_url=settings.email_smtp_url,
            key=settings.email_provider_key,
            echo=settings.is_development,
        )
    jwt = JwtKeys.from_config(settings.jwt_signing_keys_json, settings.jwt_active_kid, settings.api_base_url)
    return AppState(
        settings=settings,
        db=db,
        jwt=jwt,
        keyring=keyring_for(settings, db),
        limiter=build_rate_limiter(settings.redis_url),
        mailer=Mailer(provider=email_provider, sender=settings.email_from, logo_url=settings.email_logo_url),
        storage=build_storage(settings, jwt),
    )


def create_app(settings: Settings | None = None, state: AppState | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)
    init_monitoring(settings, "api")
    app_state = state or build_state(settings)

    hub = Hub(app_state)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        await hub.stop()
        await app_state.db.dispose()

    app = FastAPI(
        title="Diyneco API",
        version="1.0.0",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url=f"{API_PREFIX}/docs" if settings.is_development else None,
        redoc_url=None,
        lifespan=lifespan,
    )
    app.state.diyneco = app_state
    install_error_handlers(app)

    @app.exception_handler(IdempotentReplay)
    async def _replay(_: object, exc: IdempotentReplay):  # type: ignore[no-untyped-def]
        return replay_response(exc)

    api = APIRouter(
        prefix=API_PREFIX, dependencies=[Depends(reject_unknown_query), Depends(reject_card_data)]
    )
    for router in (
        health.router,
        auth.router,
        hotel.router,
        rooms.router,
        staff.router,
        devices.router,
        menu.router,
        stays.router,
        orders.router,
        guest.router,
        kitchen.router,
        room_service.router,
        requests.router,
        billing.router,
        admin.router,
        admin.hotel_router,
        reports.router,
        reports.admin_router,
        legal.router,
        legal.admin_router,
        platform_staff.router,
        company.router,
        countries.router,
        properties.router,
        site.public_router,
        site.admin_router,
        plans.router,
        plans.public_router,
        sub_invoices.admin_router,
        sub_invoices.router,
        sub_payments.router,
        sub_payments.admin_router,
        sub_payments.webhook_router,
        platform_staff.public_router,
        listing.router,
        listing.admin_router,
        inventory.router,
        bookings.router,
        marketplace.public_router,
        marketplace.auth_router,
        marketplace.customer_router,
        traveller_push.router,
        guest_phones.router,
        gratuity.router,
        table_orders.router,
        table_orders.public_router,
        table_orders.customer_router,
        online_payments.router,
        online_payments.customer_router,
        online_payments.public_router,
        online_payments.admin_router,
        care.router,
        care.admin_router,
        commission.router,
        commission.admin_router,
        reservations.router,
        reservations.public_router,
        reservations.customer_router,
        restaurant.router,
        restaurant_service.router,
        stock.router,
        restaurant.public_router,
    ):
        api.include_router(router)
    if isinstance(app_state.storage, LocalStorage):
        api.include_router(dev_storage.router)  # development only (build_storage refuses elsewhere)
    app.include_router(api)

    async def websocket(ws: WebSocket) -> None:
        await serve(ws, app_state, hub)

    app.add_api_websocket_route(f"{API_PREFIX}/ws", websocket)
    app.state.realtime_hub = hub

    # The last one added runs first.
    app.add_middleware(UnexpectedErrorMiddleware)
    app.add_middleware(BodyLimitMiddleware, skip=(f"{API_PREFIX}/dev-storage/",))
    app.add_middleware(
        CompressMiddleware,
        skip=(f"{API_PREFIX}/auth/", f"{API_PREFIX}/customer/auth/", f"{API_PREFIX}/dev-storage/"),
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_allowed_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            "If-Match",
            "X-Step-Up",
            "X-Hotel-Id",
            "X-Request-Id",
        ],
        expose_headers=[
            "ETag",
            "X-Request-Id",
            "Idempotent-Replayed",
            "RateLimit-Limit",
            "RateLimit-Remaining",
            "RateLimit-Reset",
            "Retry-After",
        ],
    )
    app.add_middleware(RequestContextMiddleware, hsts=not settings.is_development)
    return app
