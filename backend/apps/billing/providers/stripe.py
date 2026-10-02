"""Stripe adapter (OQ-2, 2026-10-02). Keys come from GatewayConfig (console, encrypted) — never from settings.

Stripe objects are read defensively: newer API versions keep the billing period on subscription items and the
invoice's subscription under `parent.subscription_details`; both places are tried.
"""

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import stripe

from apps.subscriptions.enums import SubscriptionStatus

from .base import (
    BillingProvider,
    CheckoutSession,
    ProviderError,
    ProviderEvent,
    ProviderInvoice,
    ProviderSubscriptionState,
    SignatureError,
)

STATUS = {
    "trialing": SubscriptionStatus.TRIALING,
    "active": SubscriptionStatus.ACTIVE,
    "past_due": SubscriptionStatus.PAST_DUE,
    "unpaid": SubscriptionStatus.SUSPENDED,
    "paused": SubscriptionStatus.SUSPENDED,
    "canceled": SubscriptionStatus.CANCELED,
    "incomplete": SubscriptionStatus.INCOMPLETE,
    "incomplete_expired": SubscriptionStatus.CANCELED,
}
INVOICE_STATUS = {"draft": "DRAFT", "open": "OPEN", "paid": "PAID", "void": "VOID", "uncollectible": "UNCOLLECTIBLE"}
INTERVAL = {"MONTH": "month", "YEAR": "year"}
ZERO_DECIMAL = {"BIF", "CLP", "DJF", "GNF", "JPY", "KMF", "KRW", "MGA", "PYG", "RWF", "UGX", "VND", "VUV", "XAF",
                "XOF", "XPF"}  # fmt: skip  # Stripe amounts are in the smallest unit except for these


def _get(obj: Any, *path: str, default: Any = None) -> Any:
    for key in path:
        if obj is None:
            return default
        obj = obj.get(key) if hasattr(obj, "get") else getattr(obj, key, None)
    return default if obj is None else obj


def _ts(value) -> datetime | None:
    return datetime.fromtimestamp(value, tz=UTC) if value else None


def to_minor(amount: Decimal, currency: str) -> int:
    return int(amount if currency.upper() in ZERO_DECIMAL else (amount * 100).quantize(Decimal("1")))


def from_minor(value: int | None, currency: str) -> Decimal:
    value = value or 0
    return Decimal(value) if currency.upper() in ZERO_DECIMAL else Decimal(value) / 100


def _ref(value) -> str:
    """Stripe fields hold either an id or an expanded object."""
    return value if isinstance(value, str) else _get(value, "id", default="")


class StripeProvider(BillingProvider):
    name = "stripe"

    def __init__(self, secret: str, webhook_secret: str = ""):
        if not secret:
            raise ProviderError("missing_secret")
        self.client = stripe.StripeClient(secret, max_network_retries=2)
        self.webhook_secret = webhook_secret

    def _call(self, fn, *args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except stripe.AuthenticationError as error:
            raise ProviderError("auth_failed", str(error.user_message or error)) from error
        except stripe.InvalidRequestError as error:
            raise ProviderError("invalid_request", str(error.user_message or error)) from error
        except stripe.StripeError as error:
            raise ProviderError("unavailable", str(error.user_message or error)) from error

    def check(self) -> str:
        account = self._call(self.client.v1.accounts.retrieve_current)
        return _get(account, "settings", "dashboard", "display_name") or _get(account, "id", default="")

    def create_price(self, *, plan_code, plan_name, amount, currency, interval, interval_count) -> str:
        price = self._call(
            self.client.v1.prices.create,
            params={
                "currency": currency.lower(),
                "unit_amount": to_minor(Decimal(amount), currency),
                "recurring": {"interval": INTERVAL[interval], "interval_count": interval_count},
                "product_data": {"name": plan_name, "metadata": {"plan_code": plan_code}},
                "metadata": {"plan_code": plan_code},
            },
        )
        return price.id

    def ensure_customer(self, *, user_public_id, email, existing_ref="") -> str:
        if existing_ref:
            return existing_ref
        customer = self._call(
            self.client.v1.customers.create,
            params={"email": email, "metadata": {"user": user_public_id}},
            options={"idempotency_key": f"customer-{user_public_id}"},
        )
        return customer.id

    def create_checkout(self, *, customer_ref, price_ref, trial_days, success_url, cancel_url, metadata,
                        idempotency_key) -> CheckoutSession:  # fmt: skip
        subscription_data: dict[str, Any] = {"metadata": metadata}
        if trial_days:
            subscription_data["trial_period_days"] = trial_days
        session = self._call(
            self.client.v1.checkout.sessions.create,
            params={
                "mode": "subscription",
                "customer": customer_ref,
                "line_items": [{"price": price_ref, "quantity": 1}],
                "success_url": success_url,
                "cancel_url": cancel_url,
                "client_reference_id": metadata.get("user", ""),
                "metadata": metadata,
                "subscription_data": subscription_data,
            },
            options={"idempotency_key": idempotency_key},
        )
        return CheckoutSession(session.id, session.url)

    def create_portal(self, *, customer_ref, return_url) -> str:
        portal = self._call(
            self.client.v1.billing_portal.sessions.create, params={"customer": customer_ref, "return_url": return_url}
        )
        return portal.url

    def cancel(self, *, subscription_ref) -> None:
        self._call(self.client.v1.subscriptions.update, subscription_ref, params={"cancel_at_period_end": True})

    def resume(self, *, subscription_ref) -> None:
        self._call(self.client.v1.subscriptions.update, subscription_ref, params={"cancel_at_period_end": False})

    def change_plan(self, *, subscription_ref, price_ref) -> None:
        sub = self._call(self.client.v1.subscriptions.retrieve, subscription_ref)
        item = _get(sub, "items", "data", default=[None])[0]
        self._call(
            self.client.v1.subscriptions.update,
            subscription_ref,
            params={
                "items": [{"id": _get(item, "id"), "price": price_ref}],
                "proration_behavior": "create_prorations",
                "cancel_at_period_end": False,
            },
        )

    def verify_webhook(self, *, raw_body, headers) -> ProviderEvent:
        if not self.webhook_secret:
            raise SignatureError()
        try:
            event = stripe.Webhook.construct_event(raw_body, headers.get("Stripe-Signature", ""), self.webhook_secret)
        except (ValueError, stripe.SignatureVerificationError) as error:
            raise SignatureError() from error
        obj = _get(event, "data", "object", default={})
        kind = _get(obj, "object", default="")
        subscription_ref = {
            "subscription": _get(obj, "id"),
            "invoice": _ref(_get(obj, "subscription")) or _get(obj, "parent", "subscription_details", "subscription"),
            "checkout.session": _ref(_get(obj, "subscription")),
        }.get(kind, "")
        return ProviderEvent(
            event_id=event["id"],
            event_type=event["type"],
            created_at=_ts(event["created"]) or datetime.now(tz=UTC),
            subscription_ref=subscription_ref or "",
            invoice_ref=_get(obj, "id", default="") if kind == "invoice" else _ref(_get(obj, "invoice")) or "",
            checkout_ref=_get(obj, "id", default="") if kind == "checkout.session" else "",
            summary={"object": kind, "id": _get(obj, "id", default="")},
        )

    def fetch_subscription(self, ref) -> ProviderSubscriptionState:
        sub = self._call(self.client.v1.subscriptions.retrieve, ref)
        item = (_get(sub, "items", "data", default=[]) or [None])[0]
        status = STATUS.get(_get(sub, "status", default=""), SubscriptionStatus.INCOMPLETE)
        if status == SubscriptionStatus.ACTIVE and _get(sub, "cancel_at_period_end"):
            status = SubscriptionStatus.CANCEL_AT_PERIOD_END
        return ProviderSubscriptionState(
            ref=sub.id,
            customer_ref=_ref(_get(sub, "customer")),
            price_ref=_ref(_get(item, "price")),
            status=status,
            current_period_start=_ts(_get(item, "current_period_start") or _get(sub, "current_period_start")),
            current_period_end=_ts(_get(item, "current_period_end") or _get(sub, "current_period_end")),
            trial_end=_ts(_get(sub, "trial_end")),
            cancel_at_period_end=bool(_get(sub, "cancel_at_period_end")),
            canceled_at=_ts(_get(sub, "canceled_at")),
            user_public_id=_get(sub, "metadata", "user", default=""),
        )

    def _payment_ref(self, invoice) -> str:
        if ref := _ref(_get(invoice, "payment_intent")) or _ref(_get(invoice, "charge")):
            return ref
        payments = self._call(self.client.v1.invoice_payments.list, params={"invoice": invoice.id, "limit": 1})
        first = (_get(payments, "data", default=[]) or [None])[0]
        return _ref(_get(first, "payment", "payment_intent")) or _ref(_get(first, "payment", "charge"))

    def fetch_invoice(self, ref) -> ProviderInvoice:
        invoice = self._call(self.client.v1.invoices.retrieve, ref)
        currency = (_get(invoice, "currency", default="usd")).upper()
        paid = from_minor(_get(invoice, "amount_paid"), currency)
        return ProviderInvoice(
            ref=invoice.id,
            subscription_ref=_ref(_get(invoice, "subscription"))
            or _get(invoice, "parent", "subscription_details", "subscription", default=""),
            customer_ref=_ref(_get(invoice, "customer")),
            number=_get(invoice, "number", default=""),
            currency=currency,
            amount_due=from_minor(_get(invoice, "amount_due"), currency),
            amount_paid=paid,
            amount_refunded=Decimal(0),
            status=INVOICE_STATUS.get(_get(invoice, "status", default=""), "OPEN"),
            issued_at=_ts(_get(invoice, "created")),
            paid_at=_ts(_get(invoice, "status_transitions", "paid_at")),
            hosted_url=_get(invoice, "hosted_invoice_url", default=""),
            payment_ref=self._payment_ref(invoice) if paid else "",
        )

    def refund(self, *, payment_ref, amount, currency, idempotency_key) -> tuple[str, bool]:
        key = "payment_intent" if payment_ref.startswith("pi_") else "charge"
        refund = self._call(
            self.client.v1.refunds.create,
            params={key: payment_ref, "amount": to_minor(Decimal(amount), currency)},
            options={"idempotency_key": idempotency_key},
        )
        return refund.id, _get(refund, "status") == "succeeded"
