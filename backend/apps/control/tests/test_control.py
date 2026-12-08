from datetime import timedelta

import pytest
import time_machine
from allauth.mfa.totp.internal.auth import (
    TOTP,
    format_hotp_value,
    generate_totp_secret,
    hotp_value,
    yield_hotp_counters_from_time,
)
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.utils import timezone

from apps.core import health
from apps.core.services import record_audit
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only; built at runtime so the secret scanner has nothing to flag


@pytest.fixture
def staff():
    return User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)


@pytest.fixture
def auditor(staff):
    staff.user_permissions.add(Permission.objects.get(codename="view_auditevent"))
    return User.objects.get(pk=staff.pk)  # fresh instance: permission cache


def test_P1_T14_anonymous_is_sent_to_control_login(client):
    response = client.get("/control/")
    assert response.status_code == 302
    assert response["Location"].startswith("/control/login/?next=/control/")


def test_P1_T14_non_staff_user_is_denied(client):
    client.force_login(User.objects.create_user("shopper@example.com", password=PASSWORD))
    assert client.get("/control/").status_code == 403


def test_P2_T10_staff_without_mfa_must_enrol_before_any_console_page(client, staff):
    bad = client.post("/control/login/", {"login": "Staff@Example.com", "password": "wrong"})
    assert "The email or password is not correct." in bad.content.decode()
    response = client.post("/control/login/", {"login": "Staff@Example.com", "password": PASSWORD})
    assert (response.status_code, response["Location"]) == (302, "/control/")
    for page in ("/control/", "/control/status/", "/control/users/"):
        assert client.get(page)["Location"].startswith("/accounts/2fa/totp/activate/?next=")
    assert client.post("/control/logout/").status_code == 302
    assert client.get("/control/").status_code == 302


def test_staff_reach_the_console_without_mfa_when_the_server_switches_it_off(client, staff, settings):
    settings.CONTROL_REQUIRE_MFA = False
    client.post("/control/login/", {"login": "staff@example.com", "password": PASSWORD})
    assert client.get("/control/").status_code == 200


def test_P2_T10_staff_with_totp_sign_in_with_a_code(client, staff):
    secret = generate_totp_secret()
    TOTP.activate(staff, secret)
    response = client.post("/control/login/", {"login": "staff@example.com", "password": PASSWORD})
    assert response["Location"] == "/accounts/2fa/authenticate/"  # password alone does not sign staff in
    assert client.get("/control/").status_code == 302
    code = format_hotp_value(hotp_value(secret, next(yield_hotp_counters_from_time())))
    response = client.post("/accounts/2fa/authenticate/", {"code": code})
    assert response["Location"] == "/control/"
    assert client.get("/control/").status_code == 200
    assert client.session.get_expiry_age() == 12 * 60 * 60  # staff sessions last 12 h (docs/09 §4)


def test_P2_T10_settings_writes_need_a_recent_sign_in(client, staff):
    staff.is_superuser = True
    staff.save()
    sign_in_staff(client, staff)
    with time_machine.travel(timezone.now() + timedelta(minutes=11)):
        response = client.post("/control/settings/consent-policies/", {"purpose": "TERMS", "version": "v2"})
        assert response["Location"].startswith("/accounts/reauthenticate/")


def test_P1_T14_dashboard_shows_live_counts_and_is_not_cached(client, staff):
    sign_in_staff(client, staff)
    response = client.get("/control/")
    html = response.content.decode()
    assert response.status_code == 200
    assert "no-cache" in response["Cache-Control"] or "no-store" in response["Cache-Control"]
    assert '<h3 class="mt-2 mb-0 fw-bold">249</h3>' in html  # enabled countries
    assert "English (en)" in html
    assert "USD ($)" in html


def test_P1_T14_status_page_reports_fresh_probe_results(client, staff, monkeypatch):
    def down():
        raise ConnectionError

    monkeypatch.setattr(health, "PROBES", {"database": lambda: None, "broker": down})
    sign_in_staff(client, staff)
    html = client.get("/control/status/").content.decode()
    assert "Available" in html and "Unavailable" in html
    assert "Task queue" in html


def test_P1_T14_activity_log_requires_audit_permission(client, staff):
    sign_in_staff(client, staff)
    assert client.get("/control/activity/").status_code == 403
    assert "/control/activity/" not in client.get("/control/").content.decode()  # hidden from the menu


def test_P1_T14_activity_log_is_paginated(client, auditor):
    for i in range(30):
        record_audit(action=f"test.event_{i}", target_type="core.test")
    sign_in_staff(client, auditor)
    first = client.get("/control/activity/").content.decode()
    assert "test.event_29" in first and "test.event_4" not in first
    assert "Page 1 of 2" in first
    assert "test.event_4" in client.get("/control/activity/?page=2").content.decode()
