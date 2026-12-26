"""What a payment provider plug-in is (D121).

The money goes from the guest to the property's own account at the provider. Diyneco never
holds it: it opens the provider's page, asks the provider what happened, and writes that on the
bill. Card and bank details are typed on the provider's page only.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

import httpx

from app.billing.providers import Checkout, ProviderStatus
from app.core.config import Settings

__all__ = [
    "Checkout",
    "CheckoutRequest",
    "Field",
    "Method",
    "Plugin",
    "Provider",
    "ProviderStatus",
    "RefundStatus",
]


@dataclass(frozen=True)
class Field:
    """One thing the property types in to connect. Secrets are never sent back to a screen."""

    key: str
    label: str
    help: str
    secret: bool = False
    required: bool = True
    options: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class Method:
    key: str
    label: str
    help: str


@dataclass(frozen=True)
class CheckoutRequest:
    payment_id: str
    amount_minor: int
    currency: str
    payer_reference: str  # on the guest's statement
    reference: str  # on the property's statement
    return_url: str
    expires_at: datetime
    methods: tuple[str, ...]


@dataclass(frozen=True)
class RefundStatus:
    status: Literal["pending", "succeeded", "failed"]
    reason: str | None = None


class Provider(Protocol):
    """A connected provider account."""

    async def check(self) -> None:
        """Raises VALIDATION_FAILED if the account's keys are refused."""
        ...

    async def open_checkout(self, req: CheckoutRequest) -> Checkout: ...

    async def cancel(self, ref: str) -> None: ...

    async def fetch_status(self, provider_ref: str, currency: str) -> ProviderStatus: ...

    async def refund(
        self, *, refund_key: str, payment_ref: str, amount_minor: int, currency: str, reference: str
    ) -> str:
        """Starts a refund and returns the provider's id. The same `refund_key` never pays twice."""
        ...

    async def refund_status(self, refund_ref: str) -> RefundStatus: ...

    def verify_webhook(self, headers: dict[str, str], body: bytes) -> None:
        """Raises unless the provider signed this body."""
        ...


@dataclass(frozen=True)
class Plugin:
    name: str
    label: str
    description: str
    countries: tuple[str, ...]  # empty: anywhere
    currencies: tuple[str, ...]  # empty: any
    methods: tuple[Method, ...]
    fields: tuple[Field, ...]
    steps: tuple[str, ...]  # what to do at the provider, in order
    connect: Callable[[Settings, dict[str, str], bool, httpx.AsyncClient | None], Provider]
    sandbox: bool = False  # moves no money; refused in production
    is_test_account: Callable[[dict[str, str]], bool] = lambda _c: False

    def works_in(self, country: str | None, currency: str) -> bool:
        return (not self.countries or country in self.countries) and (
            not self.currencies or currency in self.currencies
        )

    def shown(self, credentials: dict[str, str]) -> dict[str, Any]:
        """What a screen may show of the credentials: secrets only as set or not."""
        return {
            f.key: bool(credentials.get(f.key)) if f.secret else credentials.get(f.key) for f in self.fields
        }
