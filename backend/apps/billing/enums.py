from django.db import models


class Provider(models.TextChoices):
    STRIPE = "stripe"
    FAKE = "fake"  # tests and local development only; never offered in the console


class GatewayMode(models.TextChoices):
    SANDBOX = "SANDBOX"
    LIVE = "LIVE"


class EventStatus(models.TextChoices):
    RECEIVED = "RECEIVED"
    PROCESSED = "PROCESSED"
    IGNORED = "IGNORED"
    FAILED = "FAILED"


class InvoiceStatus(models.TextChoices):
    DRAFT = "DRAFT"
    OPEN = "OPEN"
    PAID = "PAID"
    VOID = "VOID"
    UNCOLLECTIBLE = "UNCOLLECTIBLE"
    REFUNDED = "REFUNDED"


class RefundStatus(models.TextChoices):
    REQUESTED = "REQUESTED"  # waits for a second approver (above the threshold)
    APPROVED = "APPROVED"
    SUBMITTED = "SUBMITTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"


class CheckoutStatus(models.TextChoices):
    CREATED = "CREATED"
    COMPLETED = "COMPLETED"
    EXPIRED = "EXPIRED"
    FAILED = "FAILED"
