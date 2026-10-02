from django.apps import AppConfig
from django.db.models.signals import post_migrate


def _schedule(**kwargs):
    """ADR-007: Beat rows for the nightly reconciliation and the daily renewal reminders (UTC)."""
    from django_celery_beat.models import CrontabSchedule, PeriodicTask

    nightly, _ = CrontabSchedule.objects.get_or_create(minute="15", hour="3", day_of_week="*", day_of_month="*",
                                                       month_of_year="*", timezone="UTC")  # fmt: skip
    morning, _ = CrontabSchedule.objects.get_or_create(minute="0", hour="9", day_of_week="*", day_of_month="*",
                                                       month_of_year="*", timezone="UTC")  # fmt: skip
    for name, schedule in (("billing.reconcile_provider", nightly), ("billing.send_renewal_reminders", morning)):
        PeriodicTask.objects.get_or_create(name=name, defaults={"task": name, "crontab": schedule})


class BillingConfig(AppConfig):
    name = "apps.billing"
    label = "billing"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_schedule, sender=self, dispatch_uid="billing.schedule")
