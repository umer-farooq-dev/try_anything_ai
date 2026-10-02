"""StripeProvider without the network: Stripe's webhook signature scheme, status and money mapping."""

import hashlib
import hmac
import json
import time
from decimal import Decimal

import pytest
import stripe

from apps.billing.providers.base import SignatureError
from apps.billing.providers.stripe import StripeProvider, from_minor, to_minor

SECRET = "whsec_unit"  # test-only


def _signed(payload: dict) -> tuple[bytes, dict]:
    body = json.dumps(payload).encode()
    stamp = int(time.time())
    signature = hmac.new(SECRET.encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    return body, {"Stripe-Signature": f"t={stamp},v1={signature}"}


def test_P5_T07_stripe_webhook_signature_and_references():
    provider = StripeProvider("sk_test_unit", SECRET)
    invoice = {"object": "invoice", "id": "in_9", "parent": {"subscription_details": {"subscription": "sub_9"}}}
    body, headers = _signed({"id": "evt_1", "object": "event", "type": "invoice.paid", "created": 1_700_000_000,
                             "data": {"object": invoice}})  # fmt: skip
    event = provider.verify_webhook(raw_body=body, headers=headers)
    assert (event.event_id, event.invoice_ref, event.subscription_ref) == ("evt_1", "in_9", "sub_9")
    with pytest.raises(SignatureError):
        provider.verify_webhook(raw_body=body + b" ", headers=headers)


def test_P5_T07_stripe_subscription_maps_to_local_status(monkeypatch):
    provider = StripeProvider("sk_test_unit", SECRET)
    sub = stripe.StripeObject.construct_from(
        {"id": "sub_1", "customer": "cus_1", "status": "active", "cancel_at_period_end": True,
         "metadata": {"user": "usr_1"},
         "items": {"data": [{"id": "si_1", "price": {"id": "price_1"}, "current_period_start": 1,
                             "current_period_end": 2}]}},
        "sk_test_unit",
    )  # fmt: skip
    monkeypatch.setattr(provider.client.v1.subscriptions, "retrieve", lambda ref: sub)
    state = provider.fetch_subscription("sub_1")
    assert (state.status, state.price_ref, state.user_public_id) == ("CANCEL_AT_PERIOD_END", "price_1", "usr_1")
    assert state.current_period_end is not None and state.current_period_end.timestamp() == 2


def test_P5_T07_minor_units():
    assert to_minor(Decimal("9.99"), "USD") == 999 and to_minor(Decimal("500"), "JPY") == 500
    assert from_minor(999, "usd") == Decimal("9.99") and from_minor(500, "JPY") == Decimal(500)
