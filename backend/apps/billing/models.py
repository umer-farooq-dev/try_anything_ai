"""docs/04 §7: payment gateway settings (console, ADR-031), provider customers, the webhook inbox, invoices,
refunds and checkout attempts. Subscription rows live in `subscriptions` and are synced from here."""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import BaseModel, PublicIdMixin

from .enums import CheckoutStatus, EventStatus, GatewayMode, InvoiceStatus, Provider, RefundStatus


class GatewayConfig(BaseModel):
    """One row per provider, edited in System settings → Payment gateways. Secrets are write-only (encrypted)."""

    provider = models.CharField(max_length=30, choices=Provider.choices, unique=True)
    enabled = models.BooleanField(default=False)
    mode = models.CharField(max_length=7, choices=GatewayMode.choices, default=GatewayMode.SANDBOX)
    title = models.CharField(max_length=80, blank=True)  # shown to customers at checkout, e.g. "Credit card"
    image_png = models.BinaryField(blank=True, default=b"")  # logo, re-encoded and resized (≤ 600×200)
    publishable_key = models.CharField(max_length=255, blank=True)
    secret_encrypted = models.TextField(blank=True)  # core.crypto token of the secret API key
    webhook_secret_encrypted = models.TextField(blank=True)  # core.crypto token of the webhook signing secret
    countries = ArrayField(models.CharField(max_length=2), default=list, blank=True)  # empty = everywhere
    currencies = ArrayField(models.CharField(max_length=3), default=list, blank=True)  # empty = any
    display_order = models.SmallIntegerField(default=0)
    last_webhook_at = models.DateTimeField(null=True, blank=True)
    last_check_at = models.DateTimeField(null=True, blank=True)
    last_check_ok = models.BooleanField(null=True, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip

    class Meta:
        ordering = ["display_order", "provider"]

    def __str__(self):
        return self.provider

    @property
    def has_secret(self) -> bool:
        return bool(self.secret_encrypted)

    @property
    def has_webhook_secret(self) -> bool:
        return bool(self.webhook_secret_encrypted)

    @property
    def has_image(self) -> bool:
        return bool(self.image_png)


class BillingCustomer(BaseModel):
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="billing_customers")
    provider = models.CharField(max_length=30)
    provider_customer_ref = models.CharField(max_length=120)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["provider", "provider_customer_ref"], name="billing_customer_ref_unique"),
            models.UniqueConstraint(fields=["provider", "user"], name="billing_customer_user_unique"),
        ]


class PaymentEvent(BaseModel):
    """Webhook inbox (ADR-017): stored before processing; the payload keeps ids and types only (no card data)."""

    provider = models.CharField(max_length=30)
    event_id = models.CharField(max_length=120)
    event_type = models.CharField(max_length=80)
    payload = models.JSONField(default=dict)
    signature_verified = models.BooleanField(default=False)
    status = models.CharField(max_length=9, choices=EventStatus.choices, default=EventStatus.RECEIVED)
    error = models.TextField(blank=True)
    provider_created_at = models.DateTimeField(null=True, blank=True)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["provider", "event_id"], name="payment_event_unique")]


class Invoice(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "inv"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="invoices")
    subscription = models.ForeignKey("subscriptions.Subscription", null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")  # fmt: skip
    provider = models.CharField(max_length=30)
    provider_invoice_ref = models.CharField(max_length=120)
    number = models.CharField(max_length=60, blank=True)
    currency = models.CharField(max_length=3)
    amount_due = models.DecimalField(max_digits=12, decimal_places=2)
    amount_paid = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    amount_refunded = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    status = models.CharField(max_length=13, choices=InvoiceStatus.choices)
    issued_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    hosted_url = models.URLField(max_length=500, blank=True)
    payment_ref = models.CharField(max_length=120, blank=True)  # what a refund is issued against

    class Meta:
        ordering = ["-issued_at", "-created_at"]
        constraints = [models.UniqueConstraint(fields=["provider", "provider_invoice_ref"], name="invoice_ref_unique")]

    def __str__(self):
        return self.public_id


class Refund(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "rfd"

    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, related_name="refunds")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    reason = models.TextField()
    status = models.CharField(max_length=9, choices=RefundStatus.choices, default=RefundStatus.REQUESTED)
    provider_refund_ref = models.CharField(max_length=120, blank=True)
    error = models.TextField(blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT,
                                    related_name="+")  # fmt: skip

    class Meta:
        ordering = ["-created_at"]
        permissions = [("approve_refund", "Can approve refunds above the threshold")]


class CheckoutAttempt(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "chk"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    price = models.ForeignKey("subscriptions.PlanPrice", on_delete=models.PROTECT, related_name="+")
    provider = models.CharField(max_length=30)
    provider_checkout_ref = models.CharField(max_length=120, blank=True)
    checkout_url = models.URLField(max_length=1000, blank=True)
    idempotency_key = models.CharField(max_length=140, unique=True)
    status = models.CharField(max_length=9, choices=CheckoutStatus.choices, default=CheckoutStatus.CREATED)
