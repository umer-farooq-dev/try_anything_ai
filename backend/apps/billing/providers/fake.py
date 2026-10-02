"""In-memory provider for tests and local runs without Stripe (ADR-017). Webhooks are signed with HMAC-SHA256."""

import hashlib
import hmac
import json
import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from .base import (
    BillingProvider,
    CheckoutSession,
    ProviderError,
    ProviderEvent,
    ProviderInvoice,
    ProviderSubscriptionState,
    SignatureError,
)


class FakeProvider(BillingProvider):
    name = "fake"
    # shared across instances so a test can play "the provider" between calls
    subscriptions: dict[str, ProviderSubscriptionState] = {}
    invoices: dict[str, ProviderInvoice] = {}
    refunds: list[tuple[str, Decimal]] = []
    fail_refunds = False

    def __init__(self, secret: str = "", webhook_secret: str = ""):
        self.secret, self.webhook_secret = secret, webhook_secret

    @classmethod
    def reset(cls) -> None:
        cls.subscriptions, cls.invoices, cls.refunds, cls.fail_refunds = {}, {}, [], False

    def check(self) -> str:
        if not self.secret:
            raise ProviderError("missing_secret")
        return "fake-account"

    def create_price(self, *, plan_code, plan_name, amount, currency, interval, interval_count) -> str:
        return f"price_{plan_code}_{amount}_{currency}_{interval}_{interval_count}".lower()

    def ensure_customer(self, *, user_public_id, email, existing_ref="") -> str:
        return existing_ref or f"cus_{user_public_id}"

    def create_checkout(self, *, customer_ref, price_ref, trial_days, success_url, cancel_url, metadata,
                        idempotency_key) -> CheckoutSession:  # fmt: skip
        ref = f"cs_{hashlib.sha256(idempotency_key.encode()).hexdigest()[:16]}"
        return CheckoutSession(ref, f"https://fake-checkout.example/{ref}")

    def create_portal(self, *, customer_ref, return_url) -> str:
        return f"https://fake-portal.example/{customer_ref}"

    def _update(self, ref: str, **changes) -> None:
        state = self.subscriptions[ref]
        self.subscriptions[ref] = ProviderSubscriptionState(**{**state.__dict__, **changes})

    def cancel(self, *, subscription_ref) -> None:
        self._update(subscription_ref, cancel_at_period_end=True, status="CANCEL_AT_PERIOD_END")

    def resume(self, *, subscription_ref) -> None:
        self._update(subscription_ref, cancel_at_period_end=False, status="ACTIVE")

    def change_plan(self, *, subscription_ref, price_ref) -> None:
        self._update(subscription_ref, price_ref=price_ref)

    @staticmethod
    def sign(body: bytes, secret: str) -> str:
        return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def verify_webhook(self, *, raw_body, headers) -> ProviderEvent:
        given = headers.get("X-Fake-Signature", "")
        if not self.webhook_secret or not hmac.compare_digest(given, self.sign(raw_body, self.webhook_secret)):
            raise SignatureError()
        data = json.loads(raw_body)
        return ProviderEvent(
            event_id=data["id"],
            event_type=data["type"],
            created_at=datetime.fromtimestamp(data["created"], tz=UTC),
            subscription_ref=data.get("subscription", ""),
            invoice_ref=data.get("invoice", ""),
            checkout_ref=data.get("checkout", ""),
            summary={"type": data["type"]},
        )

    def fetch_subscription(self, ref) -> ProviderSubscriptionState:
        if ref not in self.subscriptions:
            raise ProviderError("not_found")
        return self.subscriptions[ref]

    def fetch_invoice(self, ref) -> ProviderInvoice:
        if ref not in self.invoices:
            raise ProviderError("not_found")
        return self.invoices[ref]

    def refund(self, *, payment_ref, amount, currency, idempotency_key) -> tuple[str, bool]:
        if self.fail_refunds:
            raise ProviderError("refund_failed")
        self.refunds.append((payment_ref, amount))
        return f"re_{secrets.token_hex(6)}", True


def subscription_state(ref: str, *, user_public_id: str, price_ref: str, status: str = "ACTIVE", days: int = 30):
    """Test helper: a provider-side subscription."""
    now = datetime.now(tz=UTC)
    return ProviderSubscriptionState(ref=ref, customer_ref=f"cus_{user_public_id}", price_ref=price_ref,
                                     status=status, current_period_start=now,
                                     current_period_end=now + timedelta(days=days), trial_end=None,
                                     cancel_at_period_end=False, canceled_at=None,
                                     user_public_id=user_public_id)  # fmt: skip
