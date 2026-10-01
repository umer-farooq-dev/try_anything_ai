"""Phase 2 E2E (docs/12): guest opens the site → signs up → verifies the email → signs in on a second device →
signs that device out. The mail is read from Django's in-process outbox (the compose stack uses mailpit)."""

import re

import pytest
from django.contrib.auth import get_user_model
from django.core import mail

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("committed_db")]
PASSWORD = "Journey-" + "x" * 8  # test-only


def test_P2_E2E_guest_signup_verify_login_and_revoke_other_session(live_server, page, browser, csp_violations):
    page.goto(live_server.url + "/")
    assert page.request.post(live_server.url + "/api/v1/guest/session").ok
    assert any(cookie["name"] == "ta_guest" for cookie in page.context.cookies())

    page.goto(live_server.url + "/accounts/signup/")
    page.fill("input[name=email]", "journey@example.com")
    page.fill("input[name=password1]", PASSWORD)
    page.fill("input[name=password2]", PASSWORD)
    page.press("input[name=password2]", "Enter")
    page.wait_for_url(re.compile(r"^(?!.*/signup/)"))
    assert not any(cookie["name"] == "ta_guest" for cookie in page.context.cookies())  # merged into the user

    link = re.search(r"https?://\S+/accounts/confirm-email/[^/\s)]+/", str(mail.outbox[-1].body))
    assert link, mail.outbox[-1].body
    page.goto(link.group(0))
    page.locator("main form button[type=submit]").first.click()
    page.wait_for_load_state()
    assert get_user_model().objects.get(email="journey@example.com").email_verified_at is not None

    other = browser.new_context().new_page()  # a second device
    other.goto(live_server.url + "/accounts/login/")
    other.fill("input[name=login]", "journey@example.com")
    other.fill("input[name=password]", PASSWORD)
    other.press("input[name=password]", "Enter")
    other.wait_for_url(re.compile(r"^(?!.*/login/)"))
    other.goto(live_server.url + "/account/security/")
    assert other.url.endswith("/account/security/")

    page.goto(live_server.url + "/account/security/")
    page.locator("form[action*='/account/sessions/'] button.btn-outline-danger").first.click()
    page.wait_for_load_state()
    other.goto(live_server.url + "/account/security/")
    assert "/accounts/login/" in other.url  # the other device is signed out
    assert csp_violations == []


def test_P2_E2E_console_pages_load_under_the_csp(live_server, page, client, staff_login, csp_violations):
    admin = get_user_model().objects.create_superuser("root@example.com", password=PASSWORD)
    staff_login(client, admin)
    page.context.add_cookies(
        [{"name": "ta_session", "value": client.cookies["ta_session"].value, "url": live_server.url}]
    )
    paths = ("/control/", "/control/users/", "/control/localization/languages/", "/control/settings/roles/")
    for path in paths + ("/control/catalog/products/", "/control/catalog/categories/", "/control/settings/site/"):
        response = page.goto(live_server.url + path)
        assert response is not None and response.status == 200, path
    assert "Content-Security-Policy" in response.headers or "content-security-policy" in response.headers
    assert csp_violations == []
