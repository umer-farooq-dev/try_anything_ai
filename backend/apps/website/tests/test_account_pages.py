import pytest
from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret
from django.contrib.auth import get_user_model
from django.test import Client

from apps.accounts import selectors, services
from apps.accounts.models import ConsentRecord, UserSessionMeta

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
PIXIO = "storefront/css/style.css"
RIZZ = "control/css/app.min.css"


@pytest.fixture
def ada():
    return User.objects.create_user("ada@example.com", password=PASSWORD)


def test_P2_T11_sign_in_and_sign_up_pages_use_the_website_design(client):
    for url in ("/accounts/login/", "/accounts/signup/", "/accounts/password/reset/"):
        page = client.get(url).content.decode()
        assert PIXIO in page and RIZZ not in page, url
        assert 'class="login-area"' in page and 'class="form-control' in page, url


def test_P2_T11_header_offers_sign_in_or_my_account(client, ada):
    page = client.get("/").content.decode()
    assert "/accounts/login/" in page and "/accounts/signup/" in page
    client.force_login(ada)
    page = client.get("/").content.decode()
    assert 'href="/account/"' in page and "/accounts/signup/" not in page  # My account → dashboard (P5-T12)


def test_P2_T11_staff_two_factor_step_uses_the_console_design(client):
    staff = User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)
    TOTP.activate(staff, generate_totp_secret())
    client.post("/control/login/", {"login": "staff@example.com", "password": PASSWORD})
    page = client.get("/accounts/2fa/authenticate/").content.decode()
    assert RIZZ in page and PIXIO not in page


def test_P2_T11_staff_recovery_codes_page_links_back_to_the_console(client):
    from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes

    from conftest import sign_in_staff

    staff = User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)
    sign_in_staff(client, staff)
    RecoveryCodes.activate(staff)
    page = client.get("/accounts/2fa/recovery-codes/").content.decode()
    assert RIZZ in page and 'href="/control/"' in page


def test_P2_T11_customer_two_factor_step_uses_the_website_design(client, ada):
    TOTP.activate(ada, generate_totp_secret())
    client.post("/accounts/login/", {"login": "ada@example.com", "password": PASSWORD})
    page = client.get("/accounts/2fa/authenticate/").content.decode()
    assert PIXIO in page and RIZZ not in page


def test_P2_T11_account_pages_need_sign_in(client):
    for url in ("/account/security/", "/account/privacy/"):
        assert client.get(url)["Location"].startswith("/accounts/login/?next=")


def test_P2_T11_security_page_lists_sessions_and_signs_out_another_device(client, ada):
    phone = Client(HTTP_USER_AGENT="Mozilla/5.0 (Linux; Android 14) Chrome/128.0 Mobile Safari/537.36")
    phone.force_login(ada)
    phone.get("/")
    client.force_login(ada)
    page = client.get("/account/security/").content.decode()
    assert "Chrome · Android" in page and "This device" in page
    other = UserSessionMeta.objects.get(device_label="Chrome · Android")
    assert client.post(f"/account/sessions/{other.pk}/revoke/").status_code == 302
    assert phone.get("/account/security/").status_code == 302  # the phone is signed out
    assert selectors.active_sessions(ada).count() == 1


def test_P2_T11_cannot_sign_out_someone_elses_session(client, ada):
    mallory = User.objects.create_user("mallory@example.com", password=PASSWORD)
    victim = Client()
    victim.force_login(ada)
    victim.get("/")
    client.force_login(mallory)
    meta = UserSessionMeta.objects.get(user=ada)
    assert client.post(f"/account/sessions/{meta.pk}/revoke/").status_code == 404
    meta.refresh_from_db()
    assert meta.revoked_at is None


def test_P2_T11_privacy_page_toggles_consent(client, ada):
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    services.set_consent_policy(purpose="MARKETING", version="2026-10-01", actor=root)
    client.force_login(ada)
    page = client.get("/account/privacy/").content.decode()
    assert "Marketing messages" in page and "Policy version 2026-10-01" in page
    client.post("/account/privacy/", {"purpose": "MARKETING", "granted": "on"})
    client.post("/account/privacy/", {"purpose": "MARKETING"})  # switched off again
    assert list(ConsentRecord.objects.order_by("id").values_list("granted", "source")) == [
        (True, "WEB"),
        (False, "WEB"),
    ]
