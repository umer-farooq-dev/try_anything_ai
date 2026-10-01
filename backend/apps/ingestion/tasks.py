from celery import shared_task

from apps.core.exceptions import RetryableError

from . import selectors, services
from .enums import RunKind


@shared_task(
    name="ingestion.sync_source",
    bind=True,
    acks_late=True,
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
