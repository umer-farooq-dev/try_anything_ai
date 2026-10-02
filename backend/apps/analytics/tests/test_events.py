"""P4-T06: POST /events/batch — allowlists, dedupe, consent."""

import uuid

import pytest
from django.utils import timezone

from apps.accounts.enums import ConsentPurpose
from apps.accounts.models import ConsentPolicy
from apps.analytics.models import Event
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db
URL = "/api/v1/events/batch"


def _event(name, **extra):
    return {"event_id": str(uuid.uuid4()), "name": name, "occurred_at": timezone.now().isoformat(), **extra}


def _send(client, *events):
    return client.post(URL, {"events": list(events), "session_id": "tab-1"}, content_type="application/json")


def test_P4_T06_without_consent_only_essential_events_are_kept(client, catalog):  # noqa: F811
    product = catalog["aviator"]
    response = _send(
        client,
        _event("PDP_VIEW", product=product.public_id),
        _event("OUTBOUND_CLICK", product=product.public_id, properties={"offer": "ofr_1", "email": "a@b.c"}),
    )
    assert (response.status_code, response.json()) == (202, {"accepted": 1})
    event = Event.objects.get()
    assert (event.name, event.product, event.properties) == ("OUTBOUND_CLICK", product, {"offer": "ofr_1"})


def test_P4_T06_with_consent_everything_is_kept_once(client, catalog):  # noqa: F811
    ConsentPolicy.objects.create(purpose=ConsentPurpose.ANALYTICS, version="1")
    client.post("/api/v1/guest/session", {}, content_type="application/json")
    client.post(
        "/api/v1/me/consents",
        {"purpose": "ANALYTICS", "granted": True, "policy_version": "1"},
        content_type="application/json",
    )
    view = _event("BRAND_VIEW", brand=catalog["aviator"].brand.public_id, properties={"view": "new", "q": "free text"})
    assert _send(client, view, _event("PAGE_VIEW")).json() == {"accepted": 2}
    assert _send(client, view).json() == {"accepted": 0}  # resent event_id is stored once
    brand_view = Event.objects.get(name="BRAND_VIEW")
    assert brand_view.properties == {"view": "new"} and len(brand_view.subject_hash) == 64


def test_P4_T06_batch_limits(client):
    assert _send(client, *[_event("OUTBOUND_CLICK") for _ in range(51)]).status_code == 400
    assert _send(client, _event("NOT_AN_EVENT")).status_code == 400
