from celery import shared_task

from . import services


@shared_task(name="tryon.abandon_stale", acks_late=True)
def abandon_stale() -> int:
    """docs/06: live sessions left open longer than the console's limit become ABANDONED (usage released)."""
    return services.abandon_stale()
