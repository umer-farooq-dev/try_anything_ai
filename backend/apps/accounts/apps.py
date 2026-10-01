from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _sync_roles(**kwargs):
    from .services import sync_roles

    sync_roles()


def _schedule_purge(**kwargs):
    """ADR-007: Beat's DatabaseScheduler reads PeriodicTask rows; seed the daily purge once (03:30 UTC)."""
    from django_celery_beat.models import CrontabSchedule, PeriodicTask

    daily, _ = CrontabSchedule.objects.get_or_create(minute="30", hour="3", timezone="UTC")
    PeriodicTask.objects.get_or_create(
        name="accounts.purge_stale_sessions", defaults={"task": "accounts.purge_stale_sessions", "crontab": daily}
    )


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2). Runs after every app's migrate so
        # permissions of apps migrated later are picked up too; the sync is idempotent.
        post_migrate.connect(_sync_roles, dispatch_uid="accounts.sync_roles")
        post_migrate.connect(_schedule_purge, dispatch_uid="accounts.schedule_purge")
