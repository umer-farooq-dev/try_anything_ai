from celery import shared_task

from .exceptions import RetryableError


@shared_task(
    name="core.health_roundtrip",
    bind=True,
    acks_late=True,
    max_retries=3,
    autoretry_for=(RetryableError,),
    retry_backoff=True,
    retry_jitter=True,
)
def health_roundtrip(self, nonce: str) -> str:
    """Deployment smoke test: proves broker → worker → result. Idempotent (no side effects)."""
    return nonce
