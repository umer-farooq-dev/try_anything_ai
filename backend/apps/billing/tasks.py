from celery import shared_task

from apps.core.exceptions import RetryableError

from . import services


@shared_task(
    name="billing.process_payment_event",
    acks_late=True,
    max_retries=8,
    autoretry_for=(RetryableError,),
    retry_backoff=30,
    retry_backoff_max=1800,
)
def process_payment_event(event_pk: int) -> None:
    """docs/07 F7 step 4: fetch the provider's state for a stored webhook event and apply it."""
    services.process_event_safely(event_pk)


@shared_task(name="billing.reconcile_provider", acks_late=True)
def reconcile_provider() -> int:
    """Nightly safety net (ADR-017): every open subscription re-read from its provider."""
    return services.reconcile()


@shared_task(name="billing.send_renewal_reminders", acks_late=True)
def send_renewal_reminders() -> int:
    return services.send_renewal_reminders()
