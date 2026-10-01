from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _schedule_stale_check(**kwargs):
    """ADR-007: Beat's DatabaseScheduler reads PeriodicTask rows; seed the stale-offer check once."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    every_30_min, _ = IntervalSchedule.objects.get_or_create(every=30, period=IntervalSchedule.MINUTES)
    PeriodicTask.objects.get_or_create(
        name="catalog.mark_stale_offers", defaults={"task": "catalog.mark_stale_offers", "interval": every_30_min}
    )


class CatalogConfig(AppConfig):
    name = "apps.catalog"
    label = "catalog"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_schedule_stale_check, sender=self, dispatch_uid="catalog.schedule_stale_check")
