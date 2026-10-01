from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from apps.accounts import tasks
from apps.accounts.models import GuestSession, UserSessionMeta

pytestmark = pytest.mark.django_db
User = get_user_model()


def _guest(n: int, expires_days_ago: int) -> GuestSession:
    return GuestSession.objects.create(
        public_id=f"gst_{n}", token_hash=str(n), expires_at=timezone.now() - timedelta(days=expires_days_ago)
    )


def _meta(user, n: int, *, seen_days_ago: int, revoked_days_ago: int | None = None) -> UserSessionMeta:
    now = timezone.now()
    return UserSessionMeta.objects.create(
        user=user,
        session_key_hash=str(n),
        last_seen_at=now - timedelta(days=seen_days_ago),
        revoked_at=None if revoked_days_ago is None else now - timedelta(days=revoked_days_ago),
    )


def test_P2_T12_purge_keeps_data_until_90_days_after_expiry_or_revoke():
    user = User.objects.create_user("ada@example.com")
    _guest(1, 91)
    fresh_guest = _guest(2, 89)
    _meta(user, 1, seen_days_ago=100, revoked_days_ago=91)
    _meta(user, 2, seen_days_ago=100, revoked_days_ago=89)
    _meta(user, 3, seen_days_ago=91)  # never revoked, its session expired long ago
    _meta(user, 4, seen_days_ago=1)

    assert tasks.purge_stale_sessions.delay().get() == {"guests": 1, "session_metas": 2}
    assert list(GuestSession.objects.all()) == [fresh_guest]
    assert set(UserSessionMeta.objects.values_list("session_key_hash", flat=True)) == {"2", "4"}
    assert tasks.purge_stale_sessions.delay().get() == {"guests": 0, "session_metas": 0}  # idempotent


def test_P2_T12_purge_is_scheduled_daily_by_beat():
    task = PeriodicTask.objects.get(name="accounts.purge_stale_sessions")
    assert task.enabled and (task.crontab.hour, task.crontab.minute) == ("3", "30")
