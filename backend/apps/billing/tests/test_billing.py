"""P5-T07–T12 acceptance (phase-05.md): gateway settings, checkout, webhook inbox, ordering guard, refunds,
emails, API and console. The FakeProvider plays Stripe; StripeProvider is covered by its mapping tests."""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core import mail
from django.test import TestCase
from django.utils import timezone

from apps.billing import services
from apps.billing.enums import EventStatus, GatewayMode, RefundStatus
from apps.billing.models import CheckoutAttempt, GatewayConfig, Invoice, PaymentEvent
from apps.billing.providers.base import ProviderInvoice
from apps.billing.providers.fake import FakeProvider, subscription_state
from apps.core import crypto
from apps.core.enums import SubjectType
from apps.core.models import AuditEvent
from apps.core.subjects import Subject
from apps.subscriptions import selectors as subscriptions
from apps.subscriptions.enums import SubscriptionStatus, VersionStatus
from apps.subscriptions.models import Plan, PlanPrice, Subscription
from apps.subscriptions.services import plans
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
WEBHOOK_SECRET = "whsec_test"  # test-only


@pytest.fixture(autouse=True)
def _fake_provider():
    FakeProvider.reset()
    GatewayConfig.objects.create(provider="fake", enabled=True, title="Card", publishable_key="pk_test_x",
                                 secret_encrypted=crypto.encrypt("sk_test_x"),
                                 webhook_secret_encrypted=crypto.encrypt(WEBHOOK_SECRET))  # fmt: skip
    yield
    FakeProvider.reset()


@pytest.fixture
def plus_price():
    plus = Plan.objects.get(code="plus")
    draft = plus.versions.get(status=VersionStatus.DRAFT)
    plans.mark_previewed(version=draft)
    plans.publish_version(plan_version=draft, actor=None)
    plus.refresh_from_db()
    return services.create_price(plan=plus, amount="9.99", currency="USD", interval="MONTH", actor=None)


@pytest.fixture
def customer():
    user = User.objects.create_user("buyer@example.com", password="x" * 12)
    user.email_verified_at = timezone.now()
    user.save()
    return user


def _webhook(client, payload: dict):
    body = json.dumps(payload).encode()
    with TestCase.captureOnCommitCallbacks(execute=True):  # the processing task runs after the inbox commit
        return client.post("/api/v1/billing/webhooks/fake", body, content_type="application/json",
                       HTTP_X_FAKE_SIGNATURE=FakeProvider.sign(body, WEBHOOK_SECRET))  # fmt: skip


def _event(kind: str, *, sub="sub_1", created=None, **extra) -> dict:
    return {"id": f"evt_{uuid.uuid4().hex[:10]}", "type": kind, "created": created or int(time.time()),
            "subscription": sub, **extra}  # fmt: skip


def _plan_of(user) -> str:
    version = subscriptions.effective_plan_version(subject=Subject(SubjectType.USER, user.pk))
    assert version is not None
    return version.plan.code


def test_P5_T08_checkout_return_without_webhook_gives_no_paid_access(client, customer, plus_price):
    client.force_login(customer)
    headers = {"HTTP_IDEMPOTENCY_KEY": str(uuid.uuid4())}
    response = client.post("/api/v1/billing/checkout", {"price": plus_price.public_id},
                           content_type="application/json", **headers)  # fmt: skip
    assert response.status_code == 201 and response.json()["checkout_url"].startswith("https://fake-checkout")
    again = client.post("/api/v1/billing/checkout", {"price": plus_price.public_id},
                        content_type="application/json", **headers)  # fmt: skip
    assert again.json() == response.json() and CheckoutAttempt.objects.count() == 1  # same key, same attempt
    client.get("/account/billing/return/?checkout=cs_x")
    assert _plan_of(customer) == "free"  # returning from the provider alone changes nothing


def test_P5_T08_unverified_email_cannot_check_out(client, plus_price):
    user = User.objects.create_user("new@example.com", password="x" * 12)
    client.force_login(user)
    response = client.post("/api/v1/billing/checkout", {"price": plus_price.public_id},
                           content_type="application/json", HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))  # fmt: skip
    assert response.json()["error"]["code"] == "EMAIL_NOT_VERIFIED"


def test_P5_T09_webhook_activates_once_and_duplicates_are_not_reprocessed(client, customer, plus_price):
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=plus_price.provider_price_ref)  # fmt: skip
    event = _event("customer.subscription.created")
    assert _webhook(client, event).status_code == 200
    assert _webhook(client, event).status_code == 200  # the provider retries the same event
    assert PaymentEvent.objects.count() == 1 and PaymentEvent.objects.get().status == EventStatus.PROCESSED
    assert _plan_of(customer) == "plus"
    assert AuditEvent.objects.filter(action="subscription.status_changed").count() == 1


def test_P5_T09_bad_signature_is_refused_and_nothing_is_stored(client):
    body = json.dumps(_event("customer.subscription.created")).encode()
    response = client.post("/api/v1/billing/webhooks/fake", body, content_type="application/json",
                           HTTP_X_FAKE_SIGNATURE="forged")  # fmt: skip
    assert response.status_code == 403 and not PaymentEvent.objects.exists()


def test_P5_T09_out_of_order_events_end_in_the_providers_latest_state(client, customer, plus_price):
    ref = plus_price.provider_price_ref
    now = int(time.time())
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=ref, status="PAST_DUE")  # fmt: skip
    _webhook(client, _event("customer.subscription.updated", created=now))  # newer state arrives first
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=ref, status="ACTIVE")  # fmt: skip
    _webhook(client, _event("customer.subscription.created", created=now - 60))  # older event, delivered late
    assert Subscription.objects.get().status == SubscriptionStatus.PAST_DUE


def test_P5_T09_reconcile_repairs_a_missed_webhook(client, customer, plus_price):
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=plus_price.provider_price_ref)  # fmt: skip
    _webhook(client, _event("customer.subscription.created"))
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=plus_price.provider_price_ref,
                                                             status="CANCELED")  # fmt: skip
    assert services.reconcile() == 1
    assert Subscription.objects.get().status == SubscriptionStatus.CANCELED and _plan_of(customer) == "free"
    assert mail.outbox[-1].subject == "Your Plus plan has ended"


def test_P5_T11_paid_invoice_sends_a_receipt_in_the_customers_language(client, customer, plus_price):
    services._customer(services.provider_for("fake"), customer)
    FakeProvider.invoices["in_1"] = ProviderInvoice(
        ref="in_1", subscription_ref="", customer_ref=f"cus_{customer.public_id}", number="A-1", currency="USD",
        amount_due=Decimal("9.99"), amount_paid=Decimal("9.99"), amount_refunded=Decimal(0), status="PAID",
        issued_at=datetime.now(tz=UTC), paid_at=datetime.now(tz=UTC), hosted_url="https://pay.example/in_1",
        payment_ref="pi_1",
    )  # fmt: skip
    _webhook(client, _event("invoice.paid", sub="", invoice="in_1"))
    invoice = Invoice.objects.get()
    assert (invoice.status, invoice.amount_paid) == ("PAID", Decimal("9.99"))
    assert "$9.99" in mail.outbox[-1].body and "A-1" in mail.outbox[-1].body


def _paid_invoice(customer, amount="150.00"):
    return Invoice.objects.create(user=customer, provider="fake", provider_invoice_ref=f"in_{amount}",
                                  currency="USD", amount_due=Decimal(amount), amount_paid=Decimal(amount),
                                  status="PAID", payment_ref="pi_1")  # fmt: skip


def test_P5_T10_refund_above_the_threshold_waits_for_a_second_approver(customer):
    operator = User.objects.create_user("ops@example.com", password="x" * 12, is_staff=True)
    operator.groups.add(Group.objects.get(name="Billing Operator"))
    boss = User.objects.create_user("boss@example.com", password="x" * 12, is_staff=True)
    boss.groups.add(Group.objects.get(name="Super Admin"))
    operator, boss = User.objects.get(pk=operator.pk), User.objects.get(pk=boss.pk)  # fresh permission caches

    small = services.request_refund(invoice=_paid_invoice(customer, "50.00"), amount="50", reason="dup", actor=operator)
    assert small.status == RefundStatus.SUCCEEDED and Invoice.objects.get(pk=small.invoice_id).status == "REFUNDED"

    big = services.request_refund(invoice=_paid_invoice(customer), amount="150", reason="broken", actor=operator)
    assert big.status == RefundStatus.REQUESTED and len(FakeProvider.refunds) == 1
    with pytest.raises(Exception):  # noqa: B017 - the requester cannot approve their own refund
        services.approve_refund(refund=big, actor=operator)
    assert services.approve_refund(refund=big, actor=boss).status == RefundStatus.SUCCEEDED


def test_P5_T10_gateway_keys_must_match_the_mode_and_secrets_never_reach_the_audit_log():
    with pytest.raises(Exception):  # noqa: B017
        services.save_gateway(provider="stripe", enabled=False, mode=GatewayMode.SANDBOX, title="Card",
                              publishable_key="pk_live_x", actor=None)  # fmt: skip
    with pytest.raises(Exception):  # noqa: B017 - turning it on needs every credential
        services.save_gateway(provider="stripe", enabled=True, mode=GatewayMode.SANDBOX, title="Card",
                              publishable_key="pk_test_x", secret="sk_test_secret", actor=None)  # fmt: skip
    services.save_gateway(provider="stripe", enabled=True, mode=GatewayMode.SANDBOX, title="Card",
                          publishable_key="pk_test_x", secret="sk_test_secret", webhook_secret="whsec_abc",
                          actor=None)  # fmt: skip
    config = GatewayConfig.objects.get(provider="stripe")
    assert crypto.decrypt(config.secret_encrypted) == "sk_test_secret" and "sk_test_secret" not in str(
        AuditEvent.objects.filter(action="billing.gateway_updated").values_list("before", "after")
    )
    services.save_gateway(provider="stripe", enabled=False, mode=GatewayMode.LIVE, title="Card",
                          publishable_key="pk_live_x", actor=None)  # fmt: skip
    config.refresh_from_db()
    assert config.secret_encrypted == "" and config.webhook_secret_encrypted == ""  # test keys dropped for live


def test_P5_T12_pricing_dashboard_and_billing_pages(client, customer, plus_price):
    page = client.get("/pricing/").content.decode()
    assert "Plus" in page and "$9.99" in page and "Live try-ons" in page
    client.force_login(customer)
    assert "Free" in client.get("/account/").content.decode()
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=plus_price.provider_price_ref)  # fmt: skip
    _webhook(client, _event("customer.subscription.created"))
    billing_page = client.get("/account/billing/").content.decode()
    assert "Plus" in billing_page and "Cancel plan" in billing_page
    dashboard = client.get("/api/v1/me/dashboard").json()
    assert dashboard["subscription"]["plan"] == "plus" and dashboard["entitlements"]["plan"]["code"] == "plus"


def test_P5_T08_cancel_needs_a_recent_sign_in_and_follows_the_provider(client, customer, plus_price):
    FakeProvider.subscriptions["sub_1"] = subscription_state("sub_1", user_public_id=customer.public_id,
                                                             price_ref=plus_price.provider_price_ref)  # fmt: skip
    _webhook(client, _event("customer.subscription.created"))
    client.force_login(customer)
    assert client.post("/api/v1/subscription/cancel").json()["error"]["code"] == "REAUTH_REQUIRED"
    sub = services.cancel_subscription(user=customer)  # (re-authenticated path)
    assert sub.status == SubscriptionStatus.CANCEL_AT_PERIOD_END and _plan_of(customer) == "plus"


def test_P5_T11_renewal_reminder_is_sent_once_per_period(customer, plus_price):
    plus = Plan.objects.get(code="plus")
    assert plus.current_version is not None
    end = timezone.now() + timedelta(days=2)
    Subscription.objects.create(user=customer, plan_version=plus.current_version, price=plus_price, provider="fake",
                                provider_subscription_ref="sub_r", status="ACTIVE", current_period_end=end,
                                provider_updated_at=timezone.now())  # fmt: skip
    assert services.send_renewal_reminders() == 1
    assert services.send_renewal_reminders() == 0
    assert "renews on" in mail.outbox[-1].subject


def test_P5_T05_console_plan_and_payment_pages_for_super_admin(client):
    admin = User.objects.create_superuser("root@example.com", password="x" * 12)
    sign_in_staff(client, admin)
    plus = Plan.objects.get(code="plus")
    for path in ("/control/plans/", f"/control/plans/{plus.public_id}/", "/control/settings/payments/",
                 "/control/billing/subscriptions/", "/control/billing/invoices/"):  # fmt: skip
        assert client.get(path).status_code == 200, path
    draft = plus.versions.get(status=VersionStatus.DRAFT)
    page = client.get(f"/control/plans/versions/{draft.public_id}/?as=guest").content.decode()
    assert "Live try-ons" in page
    draft.refresh_from_db()
    assert draft.previewed_at is not None
    assert PlanPrice.objects.count() == 0
