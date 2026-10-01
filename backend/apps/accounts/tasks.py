from celery import shared_task

from . import services


@shared_task(name="accounts.purge_stale_sessions", acks_late=True)
def purge_stale_sessions() -> dict[str, int]:
    """Daily (Beat, seeded on migrate): docs/09 §1 retention for guests and session meta."""
    return services.purge_stale_sessions()
