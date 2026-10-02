from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _schedule_stale_source_check(**kwargs):
    """ADR-007: Beat reads PeriodicTask rows; seed the hourly stale-source check once."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    hourly, _ = IntervalSchedule.objects.get_or_create(every=1, period=IntervalSchedule.HOURS)
    PeriodicTask.objects.get_or_create(
        name="ingestion.check_stale_sources", defaults={"task": "ingestion.check_stale_sources", "interval": hourly}
    )


class IngestionConfig(AppConfig):
    name = "apps.ingestion"
    label = "ingestion"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_schedule_stale_source_check, sender=self, dispatch_uid="ingestion.schedule_stale")
