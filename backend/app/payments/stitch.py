"""Stitch (South Africa): bank payments and cards into the property's own Stitch account.

Field names, states and scopes were checked against Stitch's published GraphQL schema on
2026-12-24. Two things come from Stitch's general documentation and still have to be confirmed
with a test account: the `redirect_uri` parameter on the payment link, and Svix-style webhook
signatures. Neither decides whether a payment counts: that is always asked of Stitch directly.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Any
from urllib.parse import quote

import httpx

from app.billing.providers import StitchProvider, verify_svix
from app.core.config import Settings
from app.core.currencies import decimals
from app.core.errors import AppError
from app.payments.base import (
    Checkout,
    CheckoutRequest,
    Field,
    Method,
    Plugin,
    ProviderStatus,
    RefundStatus,
)

PAY, REFUND = "client_paymentrequest", "client_refund"

CREATE = """
mutation Create($input: ClientPaymentInitiationRequestCreateInput!) {
  clientPaymentInitiationRequestCreate(input: $input) { paymentInitiationRequest { id url } }
}
"""
CANCEL = """
mutation Cancel($input: PaymentInitiationRequestCancelInput!) {
  clientPaymentInitiationRequestCancel(input: $input) { __typename }
}
"""
REFUND_CREATE = """
mutation Refund($input: ClientRefundInitiateInput!) {
  clientRefundInitiate(input: $input) { refund { id } }
}
"""
# The two reasons have different types, so each needs its own name.
REFUND_STATUS = """
query RefundStatus($id: ID!) {
  node(id: $id) {
    ... on Refund {
      status {
        __typename
        ... on RefundError { failed: reason }
        ... on RefundPaused { paused: reason }
      }
    }
  }
}
"""

BANKS = (
    ("absa", "Absa"),
    ("za_access_bank", "Access Bank"),
    ("za_albaraka_bank", "Al Baraka Bank"),
    ("za_bank_zero", "Bank Zero"),
    ("za_bidvest", "Bidvest Bank"),
    ("capitec", "Capitec"),
    ("za_capitec_business", "Capitec Business"),
    ("discovery_bank", "Discovery Bank"),
    ("fnb", "FNB"),
    ("investec", "Investec"),
    ("nedbank", "Nedbank"),
    ("sasfin_bank", "Sasfin"),
    ("standard_bank", "Standard Bank"),
    ("tymebank", "TymeBank"),
)


@dataclass
class StitchAccount(StitchProvider):
    payout: dict[str, str] | None = None
    webhook_secret: str | None = None

    async def check(self) -> None:
        try:
            for scope in (PAY, REFUND):
                await self._token(scope, fresh=True)
        except AppError as exc:
            problem = str((exc.details or {}).get("problem", ""))
            if problem.startswith("token request answered 4"):
                raise AppError(
                    "VALIDATION_FAILED",
                    "Stitch did not accept these keys for payments and refunds. Check the client ID and "
                    "secret, and ask Stitch to allow both on your account.",
                ) from exc
            raise

    def _receiver(self) -> dict[str, Any]:
        if self.merchant_id:
            return {"merchantId": self.merchant_id}
        return {"beneficiary": {"bankAccount": self.payout}}

    async def open_checkout(self, req: CheckoutRequest) -> Checkout:
        data = await self._graphql(
            CREATE,
            {
                "input": {
                    "amount": self._money(req.amount_minor, req.currency),
                    "payerReference": req.payer_reference[:12],
                    "beneficiaryReference": req.reference[:20],
                    "externalReference": req.payment_id,
                    "expireAt": req.expires_at.isoformat(timespec="seconds").replace("+00:00", "Z"),
                    "paymentMethods": {m: {"enabled": True} for m in req.methods},
                    **self._receiver(),
                }
            },
        )
        r = data["clientPaymentInitiationRequestCreate"]["paymentInitiationRequest"]
        return Checkout(
            provider_ref=str(r["id"]), url=f"{r['url']}?redirect_uri={quote(req.return_url, safe='')}"
        )

    async def cancel(self, ref: str) -> None:
        await self._graphql(CANCEL, {"input": {"requestId": ref, "reason": "Replaced by the payer"}})

    async def refund(
        self, *, refund_key: str, payment_ref: str, amount_minor: int, currency: str, reference: str
    ) -> str:
        data = await self._graphql(
            REFUND_CREATE,
            {
                "input": {
                    "paymentRequestId": payment_ref,
                    "amount": self._money(amount_minor, currency),
                    "reason": "requested_by_user",
                    "nonce": refund_key,
                    "beneficiaryReference": reference[:30],
                    "externalReference": refund_key,
                }
            },
            REFUND,
        )
        return str(data["clientRefundInitiate"]["refund"]["id"])

    async def refund_status(self, refund_ref: str) -> RefundStatus:
        node = (await self._graphql(REFUND_STATUS, {"id": refund_ref}, REFUND)).get("node") or {}
        status = node.get("status") or {}
        kind = status.get("__typename")
        if kind == "RefundCompleted":
            return RefundStatus("succeeded")
        if kind == "RefundError":
            return RefundStatus("failed", str(status.get("failed") or "refused")[:200])
        reason = f"paused: {status.get('paused')}"[:200] if kind == "RefundPaused" else None
        return RefundStatus("pending", reason)

    def verify_webhook(self, headers: dict[str, str], body: bytes) -> None:
        if not self.webhook_secret:
            raise AppError("NOT_FOUND")
        verify_svix(self.webhook_secret, headers, body)

    @staticmethod
    def _money(amount_minor: int, currency: str) -> dict[str, str]:
        places = decimals(currency)
        return {"quantity": f"{Decimal(amount_minor).scaleb(-places):.{places}f}", "currency": currency}


def _connect(
    settings: Settings, c: dict[str, str], test_mode: bool, http: httpx.AsyncClient | None
) -> StitchAccount:
    account = {
        "name": c.get("account_name"),
        "bankId": c.get("bank"),
        "accountNumber": c.get("account_number"),
    }
    given = [v for v in account.values() if v]
    if not c.get("merchant_id") and len(given) != len(account):
        raise AppError(
            "VALIDATION_FAILED",
            "Say where Stitch pays the money: your Stitch merchant ID, or the full bank account.",
        )
    return StitchAccount(
        client_id=c["client_id"],
        client_secret=c["client_secret"],
        token_url=settings.stitch_token_url,
        api_url=settings.stitch_api_url,
        test_mode=test_mode,
        http=http,
        merchant_id=c.get("merchant_id"),
        payout={k: str(v) for k, v in account.items()} if len(given) == len(account) else None,
        webhook_secret=c.get("webhook_secret"),
    )


PLUGIN = Plugin(
    name="stitch",
    label="Stitch",
    description="Guests pay from their bank or by card. The money goes to your own Stitch account.",
    countries=("ZA",),
    currencies=("ZAR",),
    methods=(
        Method("eft", "Pay by bank", "Instant bank payment, approved in the guest's banking app"),
        Method("card", "Card", "Only if Stitch has switched cards on for your account"),
    ),
    fields=(
        Field("client_id", "Client ID", "From your Stitch account. Test and live accounts have their own."),
        Field("client_secret", "Client secret", "Kept encrypted and never shown again.", secret=True),
        Field(
            "merchant_id",
            "Merchant ID",
            "If Stitch gave you one. Otherwise fill in the bank account below.",
            required=False,
        ),
        Field("account_name", "Account holder", "The bank account that receives the money.", required=False),
        Field("bank", "Bank", "", required=False, options=BANKS),
        Field("account_number", "Account number", "Kept encrypted.", secret=True, required=False),
        Field(
            "webhook_secret",
            "Webhook signing secret",
            "Optional. Payments then show at once instead of within a minute.",
            secret=True,
            required=False,
        ),
    ),
    steps=(
        "Open a business account with Stitch and complete their checks.",
        "Ask Stitch for a client ID and secret that may take payments and make refunds.",
        "Give Stitch the return address shown here, so guests come back after paying.",
        "Optional: add the webhook address shown here at Stitch and copy its signing secret.",
    ),
    connect=_connect,
    is_test_account=lambda c: c.get("client_id", "").startswith("test-"),
)

__all__ = ["PLUGIN", "ProviderStatus", "StitchAccount"]
