"""Billing (ADR-017, docs/07 F7): gateway settings, checkout, webhook inbox, provider sync, invoices, refunds.

Local subscription state changes only from verified provider state: webhooks (signature checked) or a fetch from
the provider (reconciliation, or right after a staff/user action at the provider).
"""

import io
from datetime import datetime, timedelta
from decimal import Decimal

from allauth.account.internal.flows.reauthentication import did_recently_authenticate
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.utils import timezone
from PIL import Image, UnidentifiedImageError

from apps.catalog import selectors as catalog_selectors
from apps.content import services as content_services
from apps.core import crypto
from apps.core.exceptions import DomainError, RetryableError
from apps.core.services import record_audit
from apps.localization import selectors as l10n
from apps.subscriptions import selectors as subscriptions
from apps.subscriptions.enums import SubscriptionStatus
from apps.subscriptions.services import plans as plan_services
from apps.subscriptions.services import sync as subscription_sync

from .enums import CheckoutStatus, EventStatus, GatewayMode, InvoiceStatus, Provider, RefundStatus
from .models import BillingCustomer, CheckoutAttempt, GatewayConfig, Invoice, PaymentEvent, Refund
from .providers.base import BillingProvider, ProviderError, ProviderInvoice, SignatureError
from .providers.fake import FakeProvider
from .providers.stripe import StripeProvider

User = get_user_model()
MAX_IMAGE_BYTES = 20 * 1024 * 1024
IMAGE_BOX = (600, 200)
KEY_PREFIXES = {  # Stripe keys must match the selected mode (a live key in sandbox mode is a mistake)
    GatewayMode.SANDBOX: (("sk_test_", "rk_test_"), ("pk_test_",)),
    GatewayMode.LIVE: (("sk_live_", "rk_live_"), ("pk_live_",)),
}


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


# --- Gateway settings (System settings → Payment gateways, ADR-031)


def gateway(provider: str) -> GatewayConfig:
    return GatewayConfig.objects.get_or_create(provider=provider)[0]


def _resize_logo(upload) -> bytes:
    if upload.size > MAX_IMAGE_BYTES:
        raise _invalid("image", "too_large")
    try:
        opened = Image.open(upload)
        opened.load()
    except (UnidentifiedImageError, OSError):
        raise _invalid("image", "not_an_image") from None
    image = opened.convert("RGBA")
    image.thumbnail(IMAGE_BOX)
    out = io.BytesIO()
    image.save(out, format="PNG", optimize=True)
    return out.getvalue()


def save_gateway(
    *,
    provider: str,
    enabled: bool,
    mode: str,
    title: str,
    publishable_key: str,
    secret: str = "",
    webhook_secret: str = "",
    image=None,
    remove_image: bool = False,
    countries: list[str] | None = None,
    currencies: list[str] | None = None,
    display_order: int = 0,
    actor,
    request=None,
) -> GatewayConfig:
    """Blank secret fields keep the stored ones; secrets are never logged or shown back."""
    if provider not in (Provider.STRIPE,):
        raise _invalid("provider")
    if mode not in GatewayMode.values:
        raise _invalid("mode")
    title, publishable_key, secret, webhook_secret = (
        title.strip(), publishable_key.strip(), secret.strip(), webhook_secret.strip()
    )  # fmt: skip
    secret_prefixes, public_prefixes = KEY_PREFIXES[GatewayMode(mode)]
    if secret and not secret.startswith(secret_prefixes):
        raise _invalid("secret", f"key_mode_{mode.lower()}")
    if publishable_key and not publishable_key.startswith(public_prefixes):
        raise _invalid("publishable_key", f"key_mode_{mode.lower()}")
    if webhook_secret and not webhook_secret.startswith("whsec_"):
        raise _invalid("webhook_secret", "webhook_secret_format")
    known_countries, known_currencies = set(l10n.countries()), set(l10n.currencies())
    countries = sorted({c.strip().upper() for c in countries or [] if c.strip()})
    currencies = sorted({c.strip().upper() for c in currencies or [] if c.strip()})
    if any(c not in known_countries for c in countries):
        raise _invalid("countries", "unknown_country")
    if any(c not in known_currencies for c in currencies):
        raise _invalid("currencies", "unknown_currency")
    with transaction.atomic():
        config = GatewayConfig.objects.select_for_update().get_or_create(provider=provider)[0]
        before = {"enabled": config.enabled, "mode": config.mode, "title": config.title}
        mode_changed = config.mode != mode
        config.mode, config.title, config.publishable_key = mode, title, publishable_key
        if secret:
            config.secret_encrypted = crypto.encrypt(secret)
        elif mode_changed:
            config.secret_encrypted = ""  # the old key belongs to the other mode
        if webhook_secret:
            config.webhook_secret_encrypted = crypto.encrypt(webhook_secret)
        elif mode_changed:
            config.webhook_secret_encrypted = ""
        if image is not None:
            config.image_png = _resize_logo(image)
        elif remove_image:
            config.image_png = b""
        if config.publishable_key and not config.publishable_key.startswith(public_prefixes):
            raise _invalid("publishable_key", f"key_mode_{mode.lower()}")
        if enabled and not (config.secret_encrypted and config.webhook_secret_encrypted and config.publishable_key
                            and config.title):  # fmt: skip
            raise _invalid("enabled", "incomplete_credentials")
        config.enabled, config.countries, config.currencies = enabled, countries, currencies
        config.display_order, config.updated_by = display_order, actor
        config.save()
    record_audit(
        action="billing.gateway_updated", target_type="billing.gatewayconfig", target_public_id=provider, actor=actor,
        before=before,
        after={"enabled": enabled, "mode": mode, "title": title, "secret_changed": bool(secret),
               "webhook_secret_changed": bool(webhook_secret), "image_changed": image is not None or remove_image},
        request=request,
    )  # fmt: skip
    return config


def _build(config: GatewayConfig) -> BillingProvider:
    secret = crypto.decrypt(config.secret_encrypted) if config.secret_encrypted else ""
    webhook = crypto.decrypt(config.webhook_secret_encrypted) if config.webhook_secret_encrypted else ""
    if config.provider == Provider.FAKE:
        return FakeProvider(secret, webhook)
    return StripeProvider(secret, webhook)


def provider_for(name: str) -> BillingProvider:
    """The adapter of a configured provider (enabled or not: webhooks still arrive after switching off)."""
    config = GatewayConfig.objects.filter(provider=name).first()
    if config is None or not config.secret_encrypted:
        raise DomainError("FEATURE_DISABLED", details={"provider": name})
    return _build(config)


def active_gateway() -> GatewayConfig | None:
    return GatewayConfig.objects.filter(enabled=True).order_by("display_order").first()


def active_provider() -> BillingProvider:
    config = active_gateway()
    if config is None:
        raise DomainError("FEATURE_DISABLED", details={"billing": "no_gateway"})
    return _build(config)


def check_gateway(*, provider: str, actor, request=None) -> tuple[bool, str]:
    """Console "Test connection": one authenticated call with the stored key."""
    config = gateway(provider)
    try:
        account = _build(config).check()
        ok, message = True, account
    except ProviderError as error:
        ok, message = False, error.code
    config.last_check_at, config.last_check_ok = timezone.now(), ok
    config.save(update_fields=["last_check_at", "last_check_ok", "updated_at"])
    record_audit(action="billing.gateway_checked", target_type="billing.gatewayconfig", target_public_id=provider,
                 actor=actor, after={"ok": ok}, request=request)  # fmt: skip
    return ok, message


# --- Prices: created at the provider first, then stored (immutable) in subscriptions


def create_price(*, plan, amount, currency: str, interval: str, interval_count: int = 1, actor, request=None):
    plan_services.validate_price(plan=plan, amount=amount, currency=currency, interval=interval,
                                 interval_count=interval_count)  # fmt: skip
    provider = active_provider()
    try:
        ref = provider.create_price(plan_code=plan.code, plan_name=plan.name, amount=Decimal(str(amount)),
                                    currency=currency.upper(), interval=interval,
                                    interval_count=interval_count)  # fmt: skip
    except ProviderError as error:
        raise DomainError("SERVICE_UNAVAILABLE", details={"provider": error.code}) from error
    return plan_services.add_price(plan=plan, amount=amount, currency=currency, interval=interval,
                                   interval_count=interval_count, provider=provider.name, provider_price_ref=ref,
                                   actor=actor, request=request)  # fmt: skip


# --- Customer actions (docs/05 §2.9)


def _customer(provider: BillingProvider, user) -> BillingCustomer:
    row = BillingCustomer.objects.filter(provider=provider.name, user=user).first()
    if row is not None:
        return row
    ref = provider.ensure_customer(user_public_id=user.public_id, email=user.email)
    try:
        return BillingCustomer.objects.create(provider=provider.name, user=user, provider_customer_ref=ref)
    except IntegrityError:
        return BillingCustomer.objects.get(provider=provider.name, user=user)


def _wrap(error: ProviderError) -> DomainError:
    return DomainError("SERVICE_UNAVAILABLE", details={"provider": error.code})


def start_checkout(*, user, price_public_id: str, idempotency_key: str, success_url: str, cancel_url: str):
    """docs/07 F7 step 1. Paid access starts only when the provider confirms (webhook), never on return."""
    if user.email_verified_at is None:
        raise DomainError("EMAIL_NOT_VERIFIED")
    price = subscriptions.price(price_public_id)
    if price is None:
        raise DomainError("NOT_FOUND", details={"price": price_public_id})
    config = active_gateway()
    if config is None or config.provider != price.provider:
        raise DomainError("FEATURE_DISABLED", details={"billing": "no_gateway"})
    if config.currencies and price.currency not in config.currencies:
        raise DomainError("FEATURE_DISABLED", details={"currency": price.currency})
    if subscriptions.active_subscription(user.pk) is not None:
        raise DomainError("CONFLICT", fields={"subscription": ["already_subscribed"]})
    key = f"{user.pk}:{idempotency_key}"
    if attempt := CheckoutAttempt.objects.filter(idempotency_key=key).first():
        if attempt.price_id != price.pk:
            raise DomainError("IDEMPOTENCY_KEY_REUSED")
        return attempt
    provider = _build(config)
    try:
        customer = _customer(provider, user)
        session = provider.create_checkout(
            customer_ref=customer.provider_customer_ref, price_ref=price.provider_price_ref,
            trial_days=price.plan.trial_days, success_url=success_url, cancel_url=cancel_url,
            metadata={"user": user.public_id, "price": price.public_id}, idempotency_key=f"checkout-{key}",
        )  # fmt: skip
    except ProviderError as error:
        raise _wrap(error) from error
    return CheckoutAttempt.objects.create(user=user, price=price, provider=provider.name, idempotency_key=key,
                                          provider_checkout_ref=session.ref, checkout_url=session.url)  # fmt: skip


def portal_url(*, user, return_url: str) -> str:
    config = active_gateway()
    customer = BillingCustomer.objects.filter(user=user, provider=config.provider).first() if config else None
    if config is None or customer is None:
        raise DomainError("FEATURE_DISABLED", details={"billing": "no_customer"})
    provider = _build(config)
    if not provider.supports_portal:
        raise DomainError("FEATURE_DISABLED", details={"billing": "no_portal"})
    try:
        return provider.create_portal(customer_ref=customer.provider_customer_ref, return_url=return_url)
    except ProviderError as error:
        raise _wrap(error) from error


def _require_reauth(request) -> None:
    if request is not None and not did_recently_authenticate(request):
        raise DomainError("REAUTH_REQUIRED")


def _own_subscription(user):
    sub = subscriptions.active_subscription(user.pk)
    if sub is None:
        raise DomainError("NOT_FOUND", details={"subscription": "none"})
    return sub


def cancel_subscription(*, user, request=None):
    """At period end (docs/05 §2.9). The local row follows the provider's answer."""
    _require_reauth(request)
    sub = _own_subscription(user)
    provider = provider_for(sub.provider)
    try:
        provider.cancel(subscription_ref=sub.provider_subscription_ref)
    except ProviderError as error:
        raise _wrap(error) from error
    record_audit(action="subscription.cancel_requested", target_type="subscriptions.subscription",
                 target_public_id=sub.public_id, actor=user, request=request)  # fmt: skip
    return sync_subscription(provider_name=sub.provider, ref=sub.provider_subscription_ref)


def resume_subscription(*, user, request=None):
    sub = _own_subscription(user)
    provider = provider_for(sub.provider)
    try:
        provider.resume(subscription_ref=sub.provider_subscription_ref)
    except ProviderError as error:
        raise _wrap(error) from error
    return sync_subscription(provider_name=sub.provider, ref=sub.provider_subscription_ref)


def change_subscription(*, user, price_public_id: str, request=None):
    _require_reauth(request)
    sub = _own_subscription(user)
    price = subscriptions.price(price_public_id)
    if price is None or price.provider != sub.provider:
        raise DomainError("NOT_FOUND", details={"price": price_public_id})
    if price.pk == sub.price_id:
        return sub
    provider = provider_for(sub.provider)
    try:
        provider.change_plan(subscription_ref=sub.provider_subscription_ref, price_ref=price.provider_price_ref)
    except ProviderError as error:
        raise _wrap(error) from error
    record_audit(action="subscription.change_requested", target_type="subscriptions.subscription",
                 target_public_id=sub.public_id, actor=user, after={"price": price.public_id},
                 request=request)  # fmt: skip
    return sync_subscription(provider_name=sub.provider, ref=sub.provider_subscription_ref)


# --- Webhook inbox (ADR-017)


def handle_webhook(*, provider: str, raw_body: bytes, headers) -> PaymentEvent:
    """Verify → store once (unique provider+event id) → process after commit. A duplicate is not reprocessed."""
    adapter = provider_for(provider)
    event = adapter.verify_webhook(raw_body=raw_body, headers=headers)  # raises SignatureError
    row, created = PaymentEvent.objects.get_or_create(
        provider=provider, event_id=event.event_id,
        defaults={"event_type": event.event_type, "payload": {**event.summary, "subscription": event.subscription_ref,
                  "invoice": event.invoice_ref, "checkout": event.checkout_ref}, "signature_verified": True,
                  "provider_created_at": event.created_at},
    )  # fmt: skip
    GatewayConfig.objects.filter(provider=provider).update(last_webhook_at=timezone.now())
    if created:
        from .tasks import process_payment_event

        transaction.on_commit(lambda: process_payment_event.delay(row.pk))
    return row


def _user_for(provider: str, *, user_public_id: str = "", customer_ref: str = ""):
    if user_public_id and (user := User.objects.filter(public_id=user_public_id).first()):
        return user
    customer = BillingCustomer.objects.filter(provider=provider, provider_customer_ref=customer_ref).first()
    return customer.user if customer else None


def sync_subscription(*, provider_name: str, ref: str, updated_at: datetime | None = None):
    """Fetch the provider's current state and store it (ordering guard on `updated_at`)."""
    adapter = provider_for(provider_name)
    state = adapter.fetch_subscription(ref)
    user = _user_for(provider_name, user_public_id=state.user_public_id, customer_ref=state.customer_ref)
    if user is None:
        return None
    result = subscription_sync.upsert(
        provider=provider_name,
        state=subscription_sync.ProviderSubscription(
            ref=state.ref, user_id=user.pk, price=subscriptions.price_by_ref(provider_name, state.price_ref),
            status=state.status, current_period_start=state.current_period_start,
            current_period_end=state.current_period_end, trial_end=state.trial_end,
            cancel_at_period_end=state.cancel_at_period_end, canceled_at=state.canceled_at,
            updated_at=updated_at or timezone.now(),
        ),
    )  # fmt: skip
    sub = result.subscription
    if result.applied and sub is not None and result.previous_status != sub.status:
        if sub.status == SubscriptionStatus.CANCELED and result.previous_status is not None:
            _email(user, "billing.subscription_canceled", plan=sub.plan_version.plan.name)
    return sub


def sync_invoice(*, provider_name: str, ref: str) -> Invoice | None:
    data: ProviderInvoice = provider_for(provider_name).fetch_invoice(ref)
    user = _user_for(provider_name, customer_ref=data.customer_ref)
    if user is None:
        return None
    sub = subscriptions.subscription_by_ref(provider_name, data.subscription_ref) if data.subscription_ref else None
    invoice, _ = Invoice.objects.get_or_create(
        provider=provider_name, provider_invoice_ref=data.ref,
        defaults={"user": user, "currency": data.currency, "amount_due": data.amount_due, "status": data.status},
    )  # fmt: skip
    refunded = invoice.status == InvoiceStatus.REFUNDED
    invoice.user, invoice.subscription, invoice.number, invoice.currency = user, sub, data.number, data.currency
    invoice.amount_due, invoice.amount_paid = data.amount_due, data.amount_paid
    invoice.status = InvoiceStatus.REFUNDED if refunded else data.status
    invoice.issued_at, invoice.paid_at, invoice.hosted_url = data.issued_at, data.paid_at, data.hosted_url
    invoice.payment_ref = data.payment_ref or invoice.payment_ref
    invoice.save()
    return invoice


def process_event(event: PaymentEvent) -> PaymentEvent:
    """Billing queue (docs/07 F7 step 4). Provider errors are retried by the task; the nightly reconcile is the
    safety net."""
    if event.status == EventStatus.PROCESSED:
        return event
    data, kind = event.payload, event.event_type
    handled = False
    if kind.startswith("checkout.session."):
        status = {"checkout.session.completed": CheckoutStatus.COMPLETED,
                  "checkout.session.expired": CheckoutStatus.EXPIRED}.get(kind)  # fmt: skip
        if status:
            CheckoutAttempt.objects.filter(provider=event.provider, provider_checkout_ref=data.get("checkout", "")) \
                .update(status=status, updated_at=timezone.now())  # fmt: skip
        handled = True
    if kind.startswith("invoice.") and data.get("invoice"):
        invoice = sync_invoice(provider_name=event.provider, ref=data["invoice"])
        if invoice is not None and kind == "invoice.paid":
            _email(invoice.user, "billing.receipt", amount=_money(invoice.amount_paid, invoice.currency),
                   number=invoice.number or invoice.public_id, link=invoice.hosted_url)  # fmt: skip
        if invoice is not None and kind == "invoice.payment_failed":
            _email(invoice.user, "billing.payment_failed", amount=_money(invoice.amount_due, invoice.currency),
                   link=invoice.hosted_url)  # fmt: skip
        handled = True
    if data.get("subscription") and (kind.startswith(("customer.subscription.", "invoice.", "checkout.session."))):
        sync_subscription(provider_name=event.provider, ref=data["subscription"], updated_at=event.provider_created_at)
        handled = True
    event.status = EventStatus.PROCESSED if handled else EventStatus.IGNORED
    event.processed_at, event.error = timezone.now(), ""
    event.save(update_fields=["status", "processed_at", "error", "updated_at"])
    return event


def process_event_safely(event_pk: int) -> None:
    event = PaymentEvent.objects.get(pk=event_pk)
    try:
        process_event(event)
    except ProviderError as error:
        event.status, event.error = EventStatus.FAILED, error.code
        event.save(update_fields=["status", "error", "updated_at"])
        if error.code == "unavailable":
            raise RetryableError(error.code) from error


def reconcile(*, provider_name: str | None = None) -> int:
    """Nightly (ADR-017): re-read every open subscription from its provider; expire stale checkouts."""
    count = 0
    names = [provider_name] if provider_name else list(
        GatewayConfig.objects.exclude(secret_encrypted="").values_list("provider", flat=True)
    )  # fmt: skip
    for name in names:
        for sub in subscriptions.open_subscriptions(name):
            try:
                sync_subscription(provider_name=name, ref=sub.provider_subscription_ref)
                count += 1
            except ProviderError:
                continue
    CheckoutAttempt.objects.filter(status=CheckoutStatus.CREATED, created_at__lt=timezone.now() - timedelta(days=1)) \
        .update(status=CheckoutStatus.EXPIRED, updated_at=timezone.now())  # fmt: skip
    return count


def send_renewal_reminders(*, now: datetime | None = None) -> int:
    """Daily: email subscribers SiteSetting.renewal_reminder_days before renewal, once per period."""
    days = catalog_selectors.site_settings().renewal_reminder_days
    if not days:
        return 0
    now = now or timezone.now()
    from apps.subscriptions.models import Subscription

    due = Subscription.objects.filter(
        status__in=[SubscriptionStatus.ACTIVE, SubscriptionStatus.TRIALING], cancel_at_period_end=False,
        current_period_end__gt=now, current_period_end__lte=now + timedelta(days=days),
    ).select_related("user", "plan_version__plan", "price")  # fmt: skip
    sent = 0
    for sub in due:
        if sub.renewal_reminded_for == sub.current_period_end:
            continue
        amount = _money(sub.price.amount, sub.price.currency) if sub.price else ""
        _email(sub.user, "billing.renewal_reminder", plan=sub.plan_version.plan.name, amount=amount,
               date=f"{sub.current_period_end:%Y-%m-%d}")  # fmt: skip
        Subscription.objects.filter(pk=sub.pk).update(renewal_reminded_for=sub.current_period_end)
        sent += 1
    return sent


# --- Refunds (docs/09 §3: above the threshold needs a second approver)


def _threshold_exceeded(amount: Decimal, currency: str) -> bool:
    site = catalog_selectors.site_settings()
    limit, limit_currency = Decimal(site.refund_approval_threshold_amount), site.refund_approval_threshold_currency
    if currency == limit_currency:
        return amount > limit
    rate = l10n.current_rate(currency, limit_currency)
    return rate is None or amount * rate.rate > limit  # no rate: be safe and ask for approval


def request_refund(*, invoice: Invoice, amount: Decimal | str, reason: str, actor, request=None) -> Refund:
    amount = Decimal(str(amount))
    if not reason.strip():
        raise _invalid("reason", "reason_required")
    if invoice.status not in (InvoiceStatus.PAID, InvoiceStatus.REFUNDED) or not invoice.payment_ref:
        raise _invalid("invoice", "not_refundable")
    pending = sum(r.amount for r in invoice.refunds.filter(status__in=[RefundStatus.REQUESTED, RefundStatus.APPROVED,
                                                                         RefundStatus.SUBMITTED]))  # fmt: skip
    if amount <= 0 or amount > invoice.amount_paid - invoice.amount_refunded - pending:
        raise _invalid("amount", "refund_too_large")
    refund = Refund.objects.create(invoice=invoice, amount=amount, reason=reason.strip(), requested_by=actor)
    record_audit(action="billing.refund_requested", target_type="billing.refund", target_public_id=refund.public_id,
                 actor=actor, after={"amount": str(amount), "currency": invoice.currency}, request=request)  # fmt: skip
    if not _threshold_exceeded(amount, invoice.currency) or actor.has_perm("billing.approve_refund"):
        return _submit(refund, approver=actor, request=request)
    return refund


def approve_refund(*, refund: Refund, actor, request=None) -> Refund:
    if refund.status != RefundStatus.REQUESTED:
        raise DomainError("INVALID_STATE_TRANSITION")
    if not actor.has_perm("billing.approve_refund") or actor.pk == refund.requested_by_id:
        raise DomainError("PERMISSION_DENIED")
    return _submit(refund, approver=actor, request=request)


def reject_refund(*, refund: Refund, actor, request=None) -> Refund:
    if refund.status != RefundStatus.REQUESTED:
        raise DomainError("INVALID_STATE_TRANSITION")
    if not actor.has_perm("billing.approve_refund"):
        raise DomainError("PERMISSION_DENIED")
    refund.status, refund.approved_by = RefundStatus.REJECTED, actor
    refund.save(update_fields=["status", "approved_by", "updated_at"])
    record_audit(action="billing.refund_rejected", target_type="billing.refund", target_public_id=refund.public_id,
                 actor=actor, request=request)  # fmt: skip
    return refund


def _submit(refund: Refund, *, approver, request=None) -> Refund:
    invoice = refund.invoice
    refund.status, refund.approved_by = RefundStatus.APPROVED, approver
    refund.save(update_fields=["status", "approved_by", "updated_at"])
    try:
        ref, done = provider_for(invoice.provider).refund(payment_ref=invoice.payment_ref, amount=refund.amount,
                                                          currency=invoice.currency,
                                                          idempotency_key=f"refund-{refund.public_id}")  # fmt: skip
    except (ProviderError, DomainError) as error:
        refund.status, refund.error = RefundStatus.FAILED, getattr(error, "code", "failed")
        refund.save(update_fields=["status", "error", "updated_at"])
        return refund
    refund.provider_refund_ref = ref
    refund.status = RefundStatus.SUCCEEDED if done else RefundStatus.SUBMITTED
    refund.save(update_fields=["provider_refund_ref", "status", "updated_at"])
    with transaction.atomic():
        locked = Invoice.objects.select_for_update().get(pk=invoice.pk)
        locked.amount_refunded += refund.amount
        if locked.amount_refunded >= locked.amount_paid:
            locked.status = InvoiceStatus.REFUNDED
        locked.save(update_fields=["amount_refunded", "status", "updated_at"])
    record_audit(action="billing.refund_submitted", target_type="billing.refund", target_public_id=refund.public_id,
                 actor=approver, after={"status": refund.status}, request=request)  # fmt: skip
    return refund


# --- Emails (P5-T11): EmailTemplate in the recipient's language


def _money(amount: Decimal, currency: str) -> str:
    currency_row = l10n.currencies().get(currency)
    from apps.localization.services import format_amount

    return format_amount(amount, currency_row, language=l10n.defaults()[0]) if currency_row else f"{amount} {currency}"


def _email(user, key: str, **values: str) -> None:
    language = getattr(user, "locale", "") or l10n.defaults()[0]
    content_services.send_email(
        key=key, to=user.email, language=language,
        values={"name": user.get_short_name(), "site_name": l10n.t("site.name", language=language), "link": "",
                **values},
    )  # fmt: skip


__all__ = ["SignatureError", "handle_webhook", "start_checkout"]
