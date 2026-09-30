from datetime import timedelta

import pytest
import time_machine
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.test import RequestFactory
from django.utils import timezone

from apps.accounts import services
from apps.accounts.models import GuestSession
from apps.core.enums import SubjectType
from apps.core.subjects import Subject, get_subject

pytestmark = pytest.mark.django_db
User = get_user_model()
URL = "/api/v1/guest/session"
PHONE = "Mozilla/5.0 (Linux; Android 14) AppleWebKit/537.36 Chrome/128.0 Mobile Safari/537.36"


def test_P2_T05_creates_guest_with_signed_httponly_cookie(client):
    response = client.post(URL, HTTP_USER_AGENT=PHONE, REMOTE_ADDR="203.0.113.7")
    assert response.status_code == 200
    body = response.json()
    guest = GuestSession.objects.get()
    assert body["id"] == guest.public_id and body["id"].startswith("gst_")
    cookie = response.cookies["ta_guest"]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    assert guest.token_hash != cookie.value and cookie.value.startswith(guest.public_id + ":")  # signed, hash stored
    assert (guest.device_class, guest.ua_family, guest.ip_prefix) == ("MOBILE", "Chrome · Android", "203.0.113.0/24")
    assert timedelta(days=29) < guest.expires_at - timezone.now() <= timedelta(days=30)


def test_P2_T05_second_call_refreshes_the_same_guest_up_to_90_days(client):
    first = client.post(URL).json()["id"]
    guest = GuestSession.objects.get()
    start = timezone.now()
    for day in (25, 50, 75):  # used every 25 days: each call slides expiry by 30 days...
        with time_machine.travel(start + timedelta(days=day)):
            assert client.post(URL).json()["id"] == first
    guest.refresh_from_db()
    assert guest.expires_at == guest.created_at + timedelta(days=90)  # ...but never past 90 days from creation
    assert GuestSession.objects.count() == 1


def test_P2_T05_eleventh_creation_from_one_ip_prefix_in_an_hour_is_429(client):
    for n in range(10):
        client.cookies.clear()
        assert client.post(URL, REMOTE_ADDR=f"203.0.113.{n}").status_code == 200
    client.cookies.clear()
    response = client.post(URL, REMOTE_ADDR="203.0.113.99")
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    client.cookies.clear()
    assert client.post(URL, REMOTE_ADDR="198.51.100.1").status_code == 200  # other prefix unaffected


def _request(cookie=None, user=None):
    request = RequestFactory().get("/")
    if cookie:
        request.COOKIES["ta_guest"] = cookie
    request.user = user or AnonymousUser()
    guest = None if request.user.is_authenticated else services.guest_from_cookie(cookie)
    request.guest = guest  # type: ignore[attr-defined]
    return request


def test_P2_T05_get_subject_resolves_guest_user_or_nobody(client):
    guest = services.create_guest_session(request=RequestFactory().post(URL))
    cookie = services.guest_cookie_value(guest)
    assert get_subject(_request(cookie)) == Subject(SubjectType.GUEST, guest.pk)
    assert get_subject(_request(cookie[:-1] + "x")) is None  # tampered signature
    assert get_subject(_request()) is None
    user = User.objects.create_user("ada@example.com", password="x" * 12)
    assert get_subject(_request(cookie, user=user)) == Subject(SubjectType.USER, user.pk)  # a user wins over a guest
    with time_machine.travel(timezone.now() + timedelta(days=31)):
        assert get_subject(_request(cookie)) is None  # expired


def test_P2_T05_middleware_attaches_guest_to_requests(client):
    client.post(URL)
    request = client.get("/").wsgi_request
    assert request.guest is not None and request.guest == GuestSession.objects.get()
