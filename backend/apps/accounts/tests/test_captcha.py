import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import RequestFactory
from waffle.testutils import override_switch

from apps.accounts import captcha, services
from apps.accounts.models import CaptchaConfig, GuestSession
from apps.core.models import AuditEvent
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
SECRET = "turnstile-secret-value"  # noqa: S105 - fake
URL = "/api/v1/guest/session"
BROWSER = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/128.0 Safari/537.36"
SCRIPT = "python-requests/2.32"


@pytest.fixture
def ops():
    user = User.objects.create_user("ops@example.com", password=PASSWORD, is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="change_captchaconfig"))
    return User.objects.get(pk=user.pk)


@pytest.fixture
def turnstile(ops, monkeypatch, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):  # waffle flushes its cache on commit
        services.save_captcha_config(enabled=True, site_key="0x4AAA", secret=SECRET, risk_threshold=60, actor=ops)
    calls = []

    def verify(*, secret, token, remote_ip):
        calls.append((secret, token))
        return token == "good-token"

    monkeypatch.setattr(captcha, "verify", verify)
    return calls


def test_P2_T08_risk_score_uses_ua_family_and_ip_prefix_only():
    rf = RequestFactory()
    assert services.guest_risk_score(rf.post(URL, HTTP_USER_AGENT=BROWSER, REMOTE_ADDR="203.0.113.1")) == 0
    assert services.guest_risk_score(rf.post(URL, HTTP_USER_AGENT=SCRIPT, REMOTE_ADDR="203.0.113.1")) == 60
    assert services.guest_risk_score(rf.post(URL, REMOTE_ADDR="203.0.113.1")) == 40  # no user agent
    for _ in range(3):
        services.create_guest_session(request=rf.post(URL, HTTP_USER_AGENT=BROWSER, REMOTE_ADDR="203.0.113.9"))
    assert services.guest_risk_score(rf.post(URL, HTTP_USER_AGENT=BROWSER, REMOTE_ADDR="203.0.113.50")) == 30
    assert GuestSession.objects.filter(risk_score=0).count() == 1  # the score is stored on the guest


def test_P2_T08_low_risk_guest_never_sees_the_captcha(client, turnstile):
    assert client.post(URL, HTTP_USER_AGENT=BROWSER).status_code == 200
    assert turnstile == []


def test_P2_T08_risky_guest_must_pass_turnstile(client, turnstile):
    missing = client.post(URL, HTTP_USER_AGENT=SCRIPT)
    assert missing.status_code == 400
    assert missing.json()["error"]["fields"] == {"captcha_token": ["required"]}
    assert missing.json()["error"]["details"]["captcha"] == {"provider": "turnstile", "site_key": "0x4AAA"}
    bad = client.post(URL, {"captcha_token": "bad-token"}, "application/json", HTTP_USER_AGENT=SCRIPT)
    assert bad.status_code == 400 and bad.json()["error"]["fields"] == {"captcha_token": ["invalid"]}
    good = client.post(URL, {"captcha_token": "good-token"}, "application/json", HTTP_USER_AGENT=SCRIPT)
    assert good.status_code == 200
    assert turnstile[-1] == (SECRET, "good-token")  # decrypted secret sent server-side only
    assert GuestSession.objects.get().risk_score == 60


def test_P2_T08_turnstile_outage_fails_closed_for_risky_guests(client, turnstile, monkeypatch):
    def down(**kwargs):
        raise captcha.CaptchaUnavailable

    monkeypatch.setattr(captcha, "verify", down)
    response = client.post(URL, {"captcha_token": "t"}, "application/json", HTTP_USER_AGENT=SCRIPT)
    assert (response.status_code, response.json()["error"]["code"]) == (503, "SERVICE_UNAVAILABLE")


def test_P2_T08_switch_off_means_no_captcha(client, turnstile):
    with override_switch("guest_captcha", active=False):
        assert client.post(URL, HTTP_USER_AGENT=SCRIPT).status_code == 200


def test_P2_T08_console_saves_keys_threshold_and_switch(client, ops, django_capture_on_commit_callbacks):
    sign_in_staff(client, ops)
    page = client.get("/control/settings/bot-protection/")
    assert page.status_code == 200
    data = {"enabled": "on", "site_key": "0x4AAA", "secret": SECRET, "risk_threshold": "55"}
    with django_capture_on_commit_callbacks(execute=True):
        assert client.post("/control/settings/bot-protection/", data).status_code == 302
    config = CaptchaConfig.objects.get()
    assert (config.site_key, config.risk_threshold) == ("0x4AAA", 55) and SECRET not in config.secret_encrypted
    page = client.get("/control/settings/bot-protection/").content.decode()
    assert SECRET not in page and "A secret is saved" in page
    event = AuditEvent.objects.get(action="captcha.updated")
    assert event.after is not None
    assert SECRET not in str(event.after) and event.after["enabled"] is True


def test_P2_T08_cannot_switch_on_without_keys(client, ops):
    sign_in_staff(client, ops)
    response = client.post("/control/settings/bot-protection/", {"enabled": "on", "risk_threshold": "70"})
    assert response.status_code == 200 and not CaptchaConfig.objects.exists()


def test_P2_T08_siteverify_response_parsing(monkeypatch):
    import requests

    class Reply:
        def __init__(self, payload, status=200):
            self.payload, self.status = payload, status

        def raise_for_status(self):
            if self.status >= 400:
                raise requests.HTTPError(str(self.status))

        def json(self):
            return self.payload

    sent = {}

    def post(url, data, timeout):
        sent.update(data)
        return Reply({"success": data["response"] == "ok"})

    monkeypatch.setattr(requests, "post", post)
    assert captcha.verify(secret="s", token="ok", remote_ip="203.0.113.1") is True
    assert sent == {"secret": "s", "response": "ok", "remoteip": "203.0.113.1"}
    assert captcha.verify(secret="s", token="no", remote_ip=None) is False
    monkeypatch.setattr(requests, "post", lambda url, data, timeout: Reply({}, status=500))
    with pytest.raises(captcha.CaptchaUnavailable):
        captcha.verify(secret="s", token="ok", remote_ip=None)
