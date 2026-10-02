from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed(**kwargs):
    """Settings singleton, GPU config row, kind profiles (never overwritten) and the nightly Beat row."""
    from django_celery_beat.models import CrontabSchedule, PeriodicTask

    from .services import seed

    seed()
    nightly, _ = CrontabSchedule.objects.get_or_create(minute="30", hour="2", day_of_week="*", day_of_month="*",
                                                       month_of_year="*", timezone="UTC")  # fmt: skip
    PeriodicTask.objects.get_or_create(name="assets.auto_select", defaults={"task": "assets.auto_select",
                                                                             "crontab": nightly})  # fmt: skip


class AssetsConfig(AppConfig):
    name = "apps.assets"
    label = "assets"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_seed, sender=self, dispatch_uid="assets.seed")
