import re

import pytest
from allauth.account.models import EmailAddress
from django.contrib.auth import get_user_model
from django.core import mail

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


@pytest.fixture
def ada():
    user = User.objects.create_user("ada@example.com", password=PASSWORD)
    EmailAddress.objects.create(user=user, email=user.email, primary=True, verified=False)
    return user


def test_P2_T02_password_reset_is_identical_for_known_and_unknown_emails(client, ada):
    known = client.post("/accounts/password/reset/", {"email": "ada@example.com"})
    unknown = client.post("/accounts/password/reset/", {"email": "nobody@example.com"})
    assert (known.status_code, known["Location"]) == (unknown.status_code, unknown["Location"])
    # Same work on both paths (one email each), so response timing does not reveal the account.
    assert [m.to for m in mail.outbox] == [["ada@example.com"], ["nobody@example.com"]]


def test_P2_T02_sixth_failed_login_from_one_ip_prefix_is_rate_limited(client, ada):
    for n in range(1, 6):
        response = client.post(
            "/accounts/login/", {"login": f"user{n}@example.com", "password": "wrong"}, REMOTE_ADDR=f"203.0.113.{n}"
        )
        assert response.status_code == 200
        assert "not correct" in response.content.decode()  # generic: does not say which part was wrong
    blocked = client.post(
        "/accounts/login/", {"login": "ada@example.com", "password": PASSWORD}, REMOTE_ADDR="203.0.113.99"
    )
    assert blocked.status_code == 429
    assert "Too many attempts" in blocked.content.decode()


def test_P2_T02_other_ip_prefix_is_not_blocked(client, ada):
    for _ in range(6):
        client.post("/accounts/login/", {"login": "x@example.com", "password": "wrong"}, REMOTE_ADDR="203.0.113.1")
    response = client.post(
        "/accounts/login/", {"login": "ada@example.com", "password": PASSWORD}, REMOTE_ADDR="198.51.100.1"
    )
    assert response.status_code == 302


def test_P2_T02_customer_sign_in_stays_on_the_website(client, ada):
    response = client.post("/accounts/login/", {"login": "ada@example.com", "password": PASSWORD})
    assert (response.status_code, response["Location"]) == (302, "/")
    client.logout()
    assert client.get("/accounts/email/")["Location"].startswith("/accounts/login/")


def test_P2_T02_website_header_has_no_control_console_link(client):
    staff = User.objects.create_user("ops@example.com", password=PASSWORD, is_staff=True)
    client.force_login(staff)
    assert "/control/" not in client.get("/").content.decode()


def test_P2_T02_email_verification_sets_email_verified_at(client, ada):
    client.force_login(ada)
    client.post("/accounts/email/", {"action_send": "", "email": "ada@example.com"})
    match = re.search(r"/accounts/confirm-email/([^/]+)/", str(mail.outbox[-1].body))
    assert match
    key = match.group(1)
    assert client.post(f"/accounts/confirm-email/{key}/").status_code == 302
    ada.refresh_from_db()
    assert ada.email_verified_at is not None
    assert EmailAddress.objects.get(user=ada).verified
