from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed(**kwargs):
    """The Beat row that rebuilds the daily funnel (P10-T05)."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    every, _ = IntervalSchedule.objects.get_or_create(every=1, period=IntervalSchedule.HOURS)
    PeriodicTask.objects.get_or_create(name="analytics.build_funnel", defaults={"task": "analytics.build_funnel",
                                                                                "interval": every})  # fmt: skip


class AnalyticsConfig(AppConfig):
    name = "apps.analytics"
    label = "analytics"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_seed, sender=self, dispatch_uid="analytics.seed")
