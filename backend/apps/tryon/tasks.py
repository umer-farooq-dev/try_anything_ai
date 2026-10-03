from celery import shared_task

from apps.core.exceptions import RetryableError

from . import services


@shared_task(name="tryon.abandon_stale", acks_late=True)
def abandon_stale() -> int:
    """docs/06: live sessions left open longer than the console's limit become ABANDONED (usage released)."""
    return services.abandon_stale()


@shared_task(name="tryon.validate_upload", acks_late=True, autoretry_for=(RetryableError,), retry_backoff=30,
             max_retries=10)  # fmt: skip
def validate_upload(upload_pk: int) -> str:
    """P8-T02: checks a finished photo upload (retried while the malware scanner is unreachable)."""
    from . import vton

    return vton.validate_upload(upload_pk).status


@shared_task(name="tryon.run_vton_job", acks_late=True)
def run_vton_job(job_pk: int) -> str:
    """P8-T05 on the gpu-vton queue (priority from the plan's PRIORITY_QUEUE)."""
    from . import vton

    return vton.run_job(job_pk).status


@shared_task(name="tryon.expire_vton", acks_late=True)
def expire_vton() -> dict:
    """P8-T08: hourly retention of photos (24 h, or the reuse window) and results (30 days)."""
    from . import vton

    return vton.expire()
