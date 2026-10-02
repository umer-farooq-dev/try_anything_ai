from django.apps import AppConfig
from django.db.models import Q
from django.db.models.signals import post_migrate


def _seed(**kwargs):
    """P5-T02: feature keys + starting plans (never overwrites staff edits); Beat row for stale reservations."""
    from django_celery_beat.models import IntervalSchedule, PeriodicTask

    from .services.plans import seed_plans

    seed_plans()
    every_10, _ = IntervalSchedule.objects.get_or_create(every=10, period=IntervalSchedule.MINUTES)
    PeriodicTask.objects.get_or_create(
        name="subscriptions.release_stale", defaults={"task": "subscriptions.release_stale", "interval": every_10}
    )


class SubscriptionsConfig(AppConfig):
    name = "apps.subscriptions"
    label = "subscriptions"

    def ready(self):
        # post_migrate seeds are the one allowed signal use (docs/13 §2).
        post_migrate.connect(_seed, sender=self, dispatch_uid="subscriptions.seed")

        from apps.localization.translatable import Translatable, register

        from .models import Plan, PlanTranslation

        register(
            Translatable(
                owner_type="plan",
                owner_model=Plan,
                row_model=PlanTranslation,
                owner_field="plan",
                fields={"name": "name", "tagline": "tagline", "bullets": "bullets"},
                ident=lambda plan: plan.public_id,
                lookup=lambda ids: Q(public_id__in=ids),
                auto_publish=lambda plan: False,  # what customers pay for is always reviewed by staff
            )
        )
