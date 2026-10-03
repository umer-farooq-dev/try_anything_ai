from datetime import timedelta

from celery import shared_task
from django.utils import timezone

from . import services


@shared_task(name="analytics.build_funnel", acks_late=True)
def build_funnel() -> int:
    """P10-T05: rebuild yesterday (late events) and today so far; Beat runs it hourly."""
    today = timezone.now().date()
    return services.build_funnel(today - timedelta(days=1)) + services.build_funnel(today)
