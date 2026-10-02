from celery import shared_task

from . import services


@shared_task(name="catalog.mark_stale_offers", acks_late=True)
def mark_stale_offers() -> dict[str, int]:
    """Every 30 minutes (Beat, seeded on migrate): stale offers, STALE products, 14-day archive (docs/06)."""
    return services.mark_stale_offers()


@shared_task(name="catalog.find_duplicates")
def find_duplicates() -> int:
    """ADR-028 nightly duplicate scan."""
    return services.find_all_duplicates()
