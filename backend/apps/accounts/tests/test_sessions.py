from datetime import timedelta

import pytest
import time_machine
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.core.cache import cache
from django.test import Client
from django.utils import timezone

from apps.accounts import selectors, services
from apps.accounts.models import UserSessionMeta
from apps.core.models import AuditEvent

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
CHROME_ANDROID = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/128.0 Mobile Safari/537.36"
FIREFOX_WINDOWS = "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:130.0) Gecko/20100101 Firefox/130.0"


@pytest.fixture
def ada():
    return User.objects.create_user("ada@example.com", password=PASSWORD)


def _signed_in(user, ua, ip):
    client = Client(HTTP_USER_AGENT=ua, REMOTE_ADDR=ip)
    client.force_login(user)
    client.get("/")
    return client


def test_P2_T04_meta_stores_hash_family_and_prefix_only(ada):
    client = _signed_in(ada, CHROME_ANDROID, "203.0.113.7")
    meta = UserSessionMeta.objects.get(user=ada)
    key = client.session.session_key
    assert meta.session_key_hash == services.session_key_hash(key) != key
    assert (meta.device_label, meta.ip_prefix) == ("Chrome · Android", "203.0.113.0/24")


def test_P2_T04_last_seen_is_written_at_most_every_five_minutes(ada):
    client = _signed_in(ada, CHROME_ANDROID, "203.0.113.7")
    first = UserSessionMeta.objects.get(user=ada).last_seen_at
    client.get("/")
    assert UserSessionMeta.objects.get(user=ada).last_seen_at == first
    with time_machine.travel(timezone.now() + timedelta(minutes=6)):
        cache.clear()  # locmem does not follow the frozen clock; the 5-min TTL has passed
        client.get("/")
        assert UserSessionMeta.objects.get(user=ada).last_seen_at > first


def test_P2_T04_revoke_other_sessions_signs_out_the_other_device(ada):
    phone = _signed_in(ada, CHROME_ANDROID, "203.0.113.7")
    laptop = _signed_in(ada, FIREFOX_WINDOWS, "198.51.100.9")
    assert selectors.active_sessions(ada).count() == 2
    phone_key = phone.session.session_key

    request = laptop.get("/").wsgi_request
    assert services.revoke_other_sessions(request) == 1

    assert phone.get("/accounts/email/").status_code == 302  # signed out -> login redirect
    assert not Session.objects.filter(session_key=phone_key).exists()  # Django session deleted
    assert laptop.get("/accounts/email/").status_code == 200
    assert [m.device_label for m in selectors.active_sessions(ada)] == ["Firefox · Windows"]
    assert AuditEvent.objects.filter(action="session.revoked", actor_id=ada.pk).count() == 1


def test_P2_T04_cannot_revoke_another_users_session(ada):
    _signed_in(ada, CHROME_ANDROID, "203.0.113.7")
    mallory = User.objects.create_user("mallory@example.com", password=PASSWORD)
    meta = UserSessionMeta.objects.get(user=ada)
    with pytest.raises(UserSessionMeta.DoesNotExist):
        services.revoke_session(mallory, meta.pk, actor=mallory)
    meta.refresh_from_db()
    assert meta.revoked_at is None


def test_P2_T04_sign_out_closes_the_session_meta(ada):
    client = _signed_in(ada, CHROME_ANDROID, "203.0.113.7")
    client.post("/accounts/logout/")
    assert UserSessionMeta.objects.get(user=ada).revoked_at is not None
    assert selectors.active_sessions(ada).count() == 0
