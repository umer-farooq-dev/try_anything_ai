from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _seed(**kwargs):
    """Live settings row and the Beat row that abandons forgotten sessions."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    from .services import settings_row

    settings_row()
    every, _ = IntervalSchedule.objects.get_or_create(every=5, period=IntervalSchedule.MINUTES)
    PeriodicTask.objects.get_or_create(name="tryon.abandon_stale", defaults={"task": "tryon.abandon_stale",
                                                                              "interval": every})  # fmt: skip
    hourly, _ = IntervalSchedule.objects.get_or_create(every=1, period=IntervalSchedule.HOURS)
    PeriodicTask.objects.get_or_create(name="tryon.expire_vton", defaults={"task": "tryon.expire_vton",
                                                                            "interval": hourly})  # fmt: skip
    from .vton import settings_row as vton_settings

    vton_settings()


class TryonConfig(AppConfig):
    name = "apps.tryon"
    label = "tryon"

    def ready(self):
        from apps.core.subjects import register_subject_transfer

        from .services import transfer_sessions
        from .vton import transfer

        register_subject_transfer("tryon_sessions", transfer_sessions)
        register_subject_transfer("tryon_photos", transfer)
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_seed, sender=self, dispatch_uid="tryon.seed")
