"""Read side of billing: invoices, customers, the console lists."""

from django.db.models import Q

from .enums import RefundStatus
from .models import BillingCustomer, GatewayConfig, Invoice, PaymentEvent, Refund


def user_invoices(user):
    return Invoice.objects.filter(user=user).order_by("-created_at", "-id")


def has_customer(user) -> bool:
    return BillingCustomer.objects.filter(user=user).exists()


def gateways():
    return GatewayConfig.objects.order_by("display_order", "provider")


def public_gateway() -> GatewayConfig | None:
    """What the pricing page shows next to the button (title + logo)."""
    return GatewayConfig.objects.filter(enabled=True).order_by("display_order").first()


def console_invoices(*, search: str = "", status: str = ""):
    rows = Invoice.objects.select_related("user").order_by("-created_at")
    if status:
        rows = rows.filter(status=status)
    if search := search.strip():
        rows = rows.filter(Q(user__email__icontains=search) | Q(number__icontains=search)
                           | Q(provider_invoice_ref=search))  # fmt: skip
    return rows


def console_invoice(public_id: str) -> Invoice | None:
    return Invoice.objects.filter(public_id=public_id).select_related("user", "subscription").first()


def pending_refunds():
    return Refund.objects.filter(status=RefundStatus.REQUESTED).select_related("invoice__user", "requested_by")


def console_refunds():
    return Refund.objects.select_related("invoice__user", "requested_by", "approved_by").order_by("-created_at")


def refund(public_id: str) -> Refund | None:
    return Refund.objects.filter(public_id=public_id).select_related("invoice").first()


def recent_events(limit: int = 50):
    return PaymentEvent.objects.order_by("-created_at")[:limit]
