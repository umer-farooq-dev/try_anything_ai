from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed(**kwargs):
    """Settings row and the daily Beat row that ends expired agreements."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    from .services import settings_row

    settings_row()
    every, _ = IntervalSchedule.objects.get_or_create(every=1, period=IntervalSchedule.DAYS)
    PeriodicTask.objects.get_or_create(name="partners.end_agreements", defaults={"task": "partners.end_agreements",
                                                                                 "interval": every})  # fmt: skip


class PartnersConfig(AppConfig):
    name = "apps.partners"
    label = "partners"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_seed, sender=self, dispatch_uid="partners.seed")
