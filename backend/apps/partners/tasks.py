from celery import shared_task

from . import services


@shared_task(name="partners.end_agreements", acks_late=True)
def end_agreements() -> int:
    """P11: agreements past their end date run the rights flow once (daily)."""
    return services.end_expired_agreements()
