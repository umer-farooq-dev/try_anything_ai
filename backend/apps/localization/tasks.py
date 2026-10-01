from celery import shared_task

from apps.core.exceptions import RetryableError

from . import services


@shared_task(
    name="localization.translate_content",
    acks_late=True,
    max_retries=5,
    autoretry_for=(RetryableError,),
    retry_backoff=True,
    retry_jitter=True,
)
def translate_content(owner_type: str, idents: list[str], languages: list[str] | None = None) -> int:
    """F11 (ADR-026): machine translations for owners identified by public identifiers. Idempotent."""
    return services.translate_content(owner_type=owner_type, idents=idents, languages=languages)
