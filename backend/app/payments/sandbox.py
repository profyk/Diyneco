"""The test provider: the whole journey without any money. Never available in production."""

from __future__ import annotations

from app.core.errors import AppError
from app.payments.base import Checkout, CheckoutRequest, Method, Plugin, ProviderStatus, RefundStatus


class SandboxAccount:
    async def check(self) -> None:
        return None

    async def open_checkout(self, req: CheckoutRequest) -> Checkout:
        # Diyneco's own test page, which says it is a test and asks what should happen.
        site = req.return_url.removesuffix("/return")
        return Checkout(provider_ref=f"sbx_{req.payment_id}", url=f"{site}/test?payment={req.payment_id}")

    async def cancel(self, ref: str) -> None:
        return None

    async def fetch_status(self, provider_ref: str, currency: str) -> ProviderStatus:
        return ProviderStatus(status="pending")  # the test page's choice settles it

    async def refund(
        self, *, refund_key: str, payment_ref: str, amount_minor: int, currency: str, reference: str
    ) -> str:
        return f"sbx_refund_{refund_key}"

    async def refund_status(self, refund_ref: str) -> RefundStatus:
        return RefundStatus("succeeded")

    def verify_webhook(self, headers: dict[str, str], body: bytes) -> None:
        raise AppError("NOT_FOUND")


PLUGIN = Plugin(
    name="sandbox",
    label="Test payments",
    description="Try the whole journey. No money moves. Not available on the live system.",
    countries=(),
    currencies=(),
    methods=(Method("test", "Test payment", "Choose the outcome on a test page"),),
    fields=(),
    steps=(),
    connect=lambda _settings, _credentials, _test, _http: SandboxAccount(),
    sandbox=True,
)
