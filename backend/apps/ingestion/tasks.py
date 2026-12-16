from celery import shared_task

from apps.core.exceptions import RetryableError

from . import selectors, services
from .enums import RunKind


@shared_task(
    name="ingestion.takedown_products",
    acks_late=True,
    max_retries=150,  # every ≤ 10 min for ~25 h: the 24 h SLA outlasts even a long import holding the lock
    autoretry_for=(RetryableError,),
    retry_backoff=60,
    retry_backoff_max=600,
)
def takedown_products(source_public_id: str) -> int:
    """docs/07 F10: archive every product of a TAKEN_DOWN source (SLA 24 h; waits for a running import)."""
    source = selectors.source(source_public_id)
    return services.archive_taken_down(source) if source is not None else 0


@shared_task(
    name="ingestion.sync_source",
    bind=True,
    acks_late=True,
    # A polite crawl (1 request at a time, ≥ 2 s apart) of a few hundred products outlasts the default 15 min limit.
    time_limit=4 * 60 * 60,
    soft_time_limit=4 * 60 * 60 - 120,
    max_retries=3,
    autoretry_for=(RetryableError,),
    retry_backoff=60,
    retry_jitter=True,
)
def sync_source(self, source_public_id: str, kind: str = RunKind.FULL) -> str | None:
    """docs/07 F5. Idempotent: identical items change nothing; a locked or not-allowed source is skipped."""
    source = selectors.source(source_public_id)
    if source is None:
        return None
    run = services.run_source(source=source, kind=kind, task_id=self.request.id or "")
    return run.public_id if run else None


@shared_task(name="ingestion.check_stale_sources")
def check_stale_sources() -> int:
    """Hourly (seeded on migrate): SOURCE_STALE alerts for sources without a recent good run (ADR-028)."""
    return services.check_stale_sources()
