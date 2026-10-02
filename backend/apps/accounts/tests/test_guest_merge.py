import threading

import pytest
from django.contrib.auth import get_user_model
from django.db import connection
from django.test import RequestFactory

from apps.accounts import services
from apps.accounts.models import GuestSession
from apps.core import subjects
from apps.core.enums import SubjectType
from apps.core.models import AuditEvent
from apps.core.subjects import Subject

User = get_user_model()
PASSWORD = "x" * 12  # test-only


@pytest.fixture
def moves(monkeypatch):
    """A stand-in for an app that owns guest rows (favorites etc. register the same way)."""
    calls: list[tuple[Subject, Subject]] = []

    def transfer(source, target):
        calls.append((source, target))
        return 2

    monkeypatch.setattr(subjects, "_TRANSFERS", {"favorites": transfer})  # only this test's transfer
    return calls


def _guest_client(client):
    client.post("/api/v1/guest/session")
    return GuestSession.objects.get()


@pytest.mark.django_db
def test_P2_T06_signup_moves_guest_data_and_clears_the_cookie(client, moves):
    guest = _guest_client(client)
    response = client.post(
        "/accounts/signup/",
        {"email": "ada@example.com", "password1": "Correct-Horse-9", "password2": "Correct-Horse-9"},
    )
    assert response.status_code == 302
    user = User.objects.get(email="ada@example.com")
    guest.refresh_from_db()
    assert guest.merged_into == user and guest.merged_at is not None
    assert moves == [(Subject(SubjectType.GUEST, guest.pk), Subject(SubjectType.USER, user.pk))]
    assert response.cookies["ta_guest"]["max-age"] == 0  # cookie deleted
    event = AuditEvent.objects.get(action="guest.merged")
    assert event.after == {"moved": {"favorites": 2}} and event.target_public_id == guest.public_id


@pytest.mark.django_db
def test_P2_T06_login_merges_too(client, moves):
    User.objects.create_user("ada@example.com", password=PASSWORD)
    guest = _guest_client(client)
    client.post("/accounts/login/", {"login": "ada@example.com", "password": PASSWORD})
    guest.refresh_from_db()
    assert guest.merged_into is not None and len(moves) == 1


@pytest.mark.django_db
def test_P2_T06_merging_twice_changes_nothing(moves):
    user = User.objects.create_user("ada@example.com", password=PASSWORD)
    guest = services.create_guest_session(request=RequestFactory().post("/"))
    first = services.merge_guest_into_user(user=user, guest=guest)
    second = services.merge_guest_into_user(user=user, guest=guest)
    assert (first.merged, first.moved) == (True, {"favorites": 2})
    assert (second.merged, second.moved) == (False, {})
    assert len(moves) == 1 and AuditEvent.objects.filter(action="guest.merged").count() == 1
    assert services.guest_from_cookie(services.guest_cookie_value(guest)) is None  # merged guest is no subject


@pytest.mark.django_db(transaction=True)
def test_P2_T06_concurrent_merges_move_data_once(moves):
    user = User.objects.create_user("ada@example.com", password=PASSWORD)
    guest = services.create_guest_session(request=RequestFactory().post("/"))
    results = []

    def merge():
        try:
            results.append(services.merge_guest_into_user(user=user, guest=guest).merged)
        finally:
            connection.close()

    threads = [threading.Thread(target=merge) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [False, True] and len(moves) == 1
