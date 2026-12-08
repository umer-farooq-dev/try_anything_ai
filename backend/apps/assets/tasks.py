from celery import shared_task

from apps.core.exceptions import RetryableError

from . import services


@shared_task(
    name="assets.run_generation",
    acks_late=True,
    max_retries=6,
    autoretry_for=(RetryableError,),
    retry_backoff=60,
    retry_backoff_max=1800,
    time_limit=60 * 30,
)
def run_generation(job_pk: int) -> None:
    """docs/07 F6 steps 3–4 on the `assets` queue; retried while our GPU server is unreachable."""
    services.run_generation(job_pk)


@shared_task(name="assets.auto_select", acks_late=True)
def auto_select() -> dict:
    """Nightly candidate selection, only when switched on in Assets → Settings."""
    return services.auto_select()


@shared_task(name="assets.prepare_catalog", acks_late=True)
def prepare_catalog(limit: int = 500) -> dict:
    """Queue missing try-on assets using the existing database-controlled kind profiles."""
    return services.prepare_catalog(actor=None, limit=limit)
