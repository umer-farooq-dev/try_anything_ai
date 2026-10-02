"""ADR-017: the only surface billing code uses to talk to a payment provider."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal


class ProviderError(Exception):
    """The provider refused or could not be reached; `code` is a short machine reason for the console."""

    def __init__(self, code: str, message: str = ""):
        self.code = code
        super().__init__(message or code)


class SignatureError(ProviderError):
    def __init__(self):
        super().__init__("bad_signature")


@dataclass(frozen=True)
class CheckoutSession:
    ref: str
    url: str


@dataclass(frozen=True)
class ProviderEvent:
    event_id: str
    event_type: str
    created_at: datetime
    subscription_ref: str = ""
    invoice_ref: str = ""
    checkout_ref: str = ""
    summary: dict = field(default_factory=dict)  # ids and types only: stored in PaymentEvent.payload


@dataclass(frozen=True)
class ProviderSubscriptionState:
    ref: str
    customer_ref: str
    price_ref: str
    status: str  # already mapped to subscriptions SubscriptionStatus
    current_period_start: datetime | None
    current_period_end: datetime | None
    trial_end: datetime | None
    cancel_at_period_end: bool
    canceled_at: datetime | None
    user_public_id: str = ""  # from metadata set at checkout


@dataclass(frozen=True)
class ProviderInvoice:
    ref: str
    subscription_ref: str
    customer_ref: str
    number: str
    currency: str
    amount_due: Decimal
    amount_paid: Decimal
    amount_refunded: Decimal
    status: str  # billing InvoiceStatus
    issued_at: datetime | None
    paid_at: datetime | None
    hosted_url: str
    payment_ref: str


class BillingProvider(ABC):
    name: str
    supports_portal = True

    @abstractmethod
    def check(self) -> str:
        """A cheap authenticated call; returns the account name/id. Raises ProviderError."""

    @abstractmethod
    def create_price(self, *, plan_code: str, plan_name: str, amount: Decimal, currency: str, interval: str,
                     interval_count: int) -> str: ...  # fmt: skip

    @abstractmethod
    def ensure_customer(self, *, user_public_id: str, email: str, existing_ref: str = "") -> str: ...

    @abstractmethod
    def create_checkout(self, *, customer_ref: str, price_ref: str, trial_days: int, success_url: str,
                        cancel_url: str, metadata: dict, idempotency_key: str) -> CheckoutSession: ...  # fmt: skip

    @abstractmethod
    def create_portal(self, *, customer_ref: str, return_url: str) -> str: ...

    @abstractmethod
    def cancel(self, *, subscription_ref: str) -> None:
        """At period end."""

    @abstractmethod
    def resume(self, *, subscription_ref: str) -> None: ...

    @abstractmethod
    def change_plan(self, *, subscription_ref: str, price_ref: str) -> None: ...

    @abstractmethod
    def verify_webhook(self, *, raw_body: bytes, headers: dict) -> ProviderEvent:
        """Raises SignatureError when the signature does not match the webhook secret."""

    @abstractmethod
    def fetch_subscription(self, ref: str) -> ProviderSubscriptionState: ...

    @abstractmethod
    def fetch_invoice(self, ref: str) -> ProviderInvoice: ...

    @abstractmethod
    def refund(self, *, payment_ref: str, amount: Decimal, currency: str, idempotency_key: str) -> tuple[str, bool]:
        """(provider refund id, succeeded now)."""
