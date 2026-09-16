from celery import shared_task


@shared_task(ignore_result=False)
def health_roundtrip(nonce):
    """No business side effects; used by deployment smoke tests."""
    return nonce
