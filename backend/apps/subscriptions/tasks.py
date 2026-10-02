from celery import shared_task

from .services import usage


@shared_task(name="subscriptions.release_stale", acks_late=True)
def release_stale() -> int:
    """docs/04 §6: release reservations left open for more than 30 minutes."""
    return usage.release_stale()
