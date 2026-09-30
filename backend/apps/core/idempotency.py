import hashlib
import json
from collections.abc import Callable
from datetime import timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone
from rest_framework.response import Response

from .exceptions import IdempotencyKeyReused
from .models import IdempotencyRecord
from .subjects import Subject

TTL = timedelta(hours=24)


def hash_request(body) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(canonical.encode()).hexdigest()


def _replay(record: IdempotencyRecord, request_hash: str) -> Response:
    if record.request_hash != request_hash:
        raise IdempotencyKeyReused()
    response = Response(record.response_body, status=record.response_status)
    response["Idempotent-Replayed"] = "true"
    return response


def run_idempotent(
    *, scope: str, subject: Subject, key: str, request_hash: str, fn: Callable[[], Response]
) -> Response:
    """Run fn once per (scope, subject, key) for 24 h (docs/05 §1.6).

    The record row is inserted before fn runs, in the same transaction: a concurrent duplicate blocks on the
    unique index until the first commits, then replays its stored response. If fn raises, everything rolls back
    and the key can be retried.
    """
    lookup = {"scope": scope, "subject_type": subject.type, "subject_id": subject.id, "key": key}
    now = timezone.now()
    with transaction.atomic():
        IdempotencyRecord.objects.filter(**lookup, expires_at__lte=now).delete()
        try:
            with transaction.atomic():
                record = IdempotencyRecord.objects.create(
                    **lookup, request_hash=request_hash, response_status=0, response_body={}, expires_at=now + TTL
                )
        except IntegrityError:
            return _replay(IdempotencyRecord.objects.get(**lookup), request_hash)
        response = fn()
        record.response_status = response.status_code
        record.response_body = response.data
        record.save(update_fields=["response_status", "response_body", "updated_at"])
    return response
