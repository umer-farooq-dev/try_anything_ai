"""Atomic usage (ADR-016): reserve under a row lock, then commit or release exactly once per reservation."""

from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core.exceptions import DomainError
from apps.core.models import new_public_id
from apps.core.subjects import Subject

from .. import selectors
from ..enums import FeatureType, LedgerEntry
from ..models import UsageCounter, UsageLedger
from . import entitlements

STALE_AFTER = timedelta(minutes=30)  # docs/04 §6: reservations without commit/release are released after 30 min


@dataclass(frozen=True)
class Reservation:
    reservation_id: str
    expires_at: datetime
    decision: entitlements.Decision | None = None


def _close_key(reservation_id: str) -> str:
    return f"{reservation_id}:close"  # COMMIT and RELEASE share it: only one can ever be written


def reserve(
    *,
    subject: Subject,
    feature: str,
    amount: int = 1,
    idempotency_key: str,
    reference: tuple[str, str] = ("", ""),
    brand=None,
    category=None,
) -> Reservation:
    """Hold `amount` of a COUNT feature. Raises GUEST_LIMIT_SIGNUP_REQUIRED / QUOTA_EXCEEDED / ENTITLEMENT_DENIED."""
    key = f"{subject.type}:{subject.id}:{idempotency_key}"
    if existing := UsageLedger.objects.filter(idempotency_key=key).first():
        return Reservation(existing.reservation_id, existing.created_at + STALE_AFTER)
    now = timezone.now()
    decision = entitlements.decide(subject=subject, feature=feature, brand=brand, category=category)
    if decision.code == "ENTITLEMENT_DENIED" or decision.plan_version is None:
        raise DomainError("ENTITLEMENT_DENIED", details={"feature": feature})
    if selectors.features()[feature].data_type != FeatureType.COUNT:
        raise DomainError("VALIDATION_ERROR", fields={"feature": ["not_countable"]})
    start, end = entitlements.window(subject, decision.reset_period, now)
    try:
        with transaction.atomic():
            counter, _ = UsageCounter.objects.get_or_create(
                subject_type=subject.type,
                subject_id=subject.id,
                feature=selectors.features()[feature],
                window_start=start,
                defaults={"window_end": end},
            )
            counter = UsageCounter.objects.select_for_update().get(pk=counter.pk)
            used, reserved, _ = entitlements.usage(counter, decision.reset_period, now)
            if not decision.unlimited and used + reserved + amount > (decision.limit or 0):
                code = "GUEST_LIMIT_SIGNUP_REQUIRED" if subject.type == "GUEST" else "QUOTA_EXCEEDED"
                raise DomainError(code, details={"feature": feature, "resets_at": decision.resets_at})
            counter.reserved += amount
            counter.limit_snapshot = decision.value
            counter.save(update_fields=["reserved", "limit_snapshot", "updated_at"])
            reservation_id = new_public_id("rsv")
            UsageLedger.objects.create(
                counter=counter,
                entry_type=LedgerEntry.RESERVE,
                amount=amount,
                reservation_id=reservation_id,
                idempotency_key=key,
                reference_type=reference[0],
                reference_public_id=reference[1],
            )
    except IntegrityError:  # the same idempotency key raced us: return the winner's reservation
        existing = UsageLedger.objects.get(idempotency_key=key)
        return Reservation(existing.reservation_id, existing.created_at + STALE_AFTER)
    selectors.invalidate_subject(subject)
    return Reservation(reservation_id, now + STALE_AFTER, decision)


def _close(reservation_id: str, entry_type: str, *, actor=None) -> bool:
    """Commit or release a reservation once; a second call (either kind) changes nothing. True if it closed it."""
    held = UsageLedger.objects.filter(reservation_id=reservation_id, entry_type=LedgerEntry.RESERVE).first()
    if held is None:
        raise DomainError("NOT_FOUND", details={"reservation": reservation_id})
    with transaction.atomic():
        counter = UsageCounter.objects.select_for_update().get(pk=held.counter_id)
        if UsageLedger.objects.filter(idempotency_key=_close_key(reservation_id)).exists():
            return False
        counter.reserved -= held.amount
        if entry_type == LedgerEntry.COMMIT:
            counter.consumed += held.amount
        counter.save(update_fields=["reserved", "consumed", "updated_at"])
        UsageLedger.objects.create(
            counter=counter,
            entry_type=entry_type,
            amount=held.amount,
            reservation_id=reservation_id,
            idempotency_key=_close_key(reservation_id),
            reference_type=held.reference_type,
            reference_public_id=held.reference_public_id,
            actor=actor,
        )
    return True


def commit(*, reservation_id: str) -> bool:
    return _close(reservation_id, LedgerEntry.COMMIT)


def release(*, reservation_id: str, reason: str = "") -> bool:
    return _close(reservation_id, LedgerEntry.RELEASE)


def release_stale(*, now: datetime | None = None) -> int:
    """Task `subscriptions.release_stale`: reservations older than 30 min with no commit/release."""
    cutoff = (now or timezone.now()) - STALE_AFTER
    closed = UsageLedger.objects.filter(entry_type__in=[LedgerEntry.COMMIT, LedgerEntry.RELEASE]).values(
        "reservation_id"
    )
    stale = UsageLedger.objects.filter(entry_type=LedgerEntry.RESERVE, created_at__lt=cutoff).exclude(
        reservation_id__in=closed
    )
    return sum(_close(row.reservation_id, LedgerEntry.RELEASE) for row in stale)
