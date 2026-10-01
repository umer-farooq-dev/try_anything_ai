import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission

from apps.accounts import selectors, services
from apps.accounts.models import ConsentRecord
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError, ImmutableRecordError
from apps.core.models import AuditEvent
from apps.core.subjects import Subject
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
URL = "/api/v1/me/consents"


@pytest.fixture
def ops():
    user = User.objects.create_user("ops@example.com", password=PASSWORD, is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="change_consentpolicy"))
    return User.objects.get(pk=user.pk)


@pytest.fixture
def camera_policy(ops):
    return services.set_consent_policy(purpose="CAMERA_LIVE", version="2026-10-01", actor=ops)


def _state(response, purpose):
    return next(item for item in response.json() if item["purpose"] == purpose)


def test_P2_T07_without_a_subject_consents_need_a_guest_or_user(client):
    response = client.get(URL)
    assert (response.status_code, response.json()["error"]["code"]) == (401, "SUBJECT_REQUIRED")


def test_P2_T07_guest_grants_and_revokes_append_records(client, camera_policy):
    client.post("/api/v1/guest/session")
    assert _state(client.get(URL), "CAMERA_LIVE")["granted"] is None  # never asked
    grant = client.post(
        URL, {"purpose": "CAMERA_LIVE", "granted": True, "policy_version": "2026-10-01"}, "application/json"
    )
    assert grant.status_code == 201 and grant.json()["up_to_date"] is True
    client.post(URL, {"purpose": "CAMERA_LIVE", "granted": False, "policy_version": "2026-10-01"}, "application/json")

    records = list(ConsentRecord.objects.order_by("id"))
    assert [(r.granted, r.source, r.subject_type) for r in records] == [(True, "WEB", "GUEST"), (False, "WEB", "GUEST")]
    state = _state(client.get(URL), "CAMERA_LIVE")
    assert (state["granted"], state["up_to_date"]) == (False, False)  # latest wins, earlier row unchanged


def test_P2_T07_grant_must_name_the_version_in_force(client, camera_policy):
    client.post("/api/v1/guest/session")
    stale = client.post(
        URL, {"purpose": "CAMERA_LIVE", "granted": True, "policy_version": "2020-01-01"}, "application/json"
    )
    assert stale.status_code == 400 and stale.json()["error"]["fields"] == {"policy_version": ["not_current"]}
    unset = client.post(URL, {"purpose": "MARKETING", "granted": True, "policy_version": "x"}, "application/json")
    assert unset.status_code == 400  # no version published for MARKETING yet
    assert ConsentRecord.objects.count() == 0


def test_P2_T07_new_policy_version_makes_old_grants_out_of_date(ops, camera_policy):
    subject = Subject(SubjectType.USER, ops.pk)
    services.record_consent(
        subject=subject, purpose="CAMERA_LIVE", granted=True, policy_version="2026-10-01", source="WEB"
    )
    services.set_consent_policy(purpose="CAMERA_LIVE", version="2027-01-01", actor=ops)
    state = next(s for s in selectors.consent_state(subject) if s["purpose"] == "CAMERA_LIVE")
    assert (state["granted"], state["up_to_date"], state["current_policy_version"]) == (True, False, "2027-01-01")
    assert AuditEvent.objects.filter(action="consent_policy.updated").count() == 2


def test_P2_T07_consent_records_are_immutable(ops, camera_policy):
    subject = Subject(SubjectType.USER, ops.pk)
    record = services.record_consent(
        subject=subject, purpose="CAMERA_LIVE", granted=True, policy_version="2026-10-01", source="WEB"
    )
    record.granted = False
    with pytest.raises(ImmutableRecordError):
        record.save()
    with pytest.raises(ImmutableRecordError):
        ConsentRecord.objects.filter(pk=record.pk).update(granted=False)
    with pytest.raises(DomainError):
        services.record_consent(subject=subject, purpose="NOPE", granted=True, policy_version="1", source="WEB")


def test_P2_T07_console_sets_policy_versions(client, ops):
    sign_in_staff(client, ops)
    assert "Consent policies" in client.get("/control/").content.decode()
    response = client.post("/control/settings/consent-policies/", {"purpose": "TERMS", "version": "2026-10-01"})
    assert response.status_code == 302
    assert selectors.consent_policies() == {"TERMS": "2026-10-01"}
    bad = client.post("/control/settings/consent-policies/", {"purpose": "TERMS", "version": ""})
    assert bad.status_code == 200 and selectors.consent_policies() == {"TERMS": "2026-10-01"}


def test_P2_T07_console_page_needs_permission(client):
    staff = User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)
    sign_in_staff(client, staff)
    assert client.get("/control/settings/consent-policies/").status_code == 403
