"""Subscription rows change only from verified provider state (docs/06 "Subscription (local)"); billing calls this."""

from dataclasses import dataclass
from datetime import datetime

from django.db import transaction

from apps.core.enums import SubjectType
from apps.core.services import record_audit
from apps.core.subjects import Subject

from .. import selectors
from ..enums import SubscriptionStatus
from ..models import PlanPrice, Subscription


@dataclass(frozen=True)
class ProviderSubscription:
    """What a provider adapter reports, already mapped to our statuses."""

    ref: str
    user_id: int
    price: PlanPrice | None
    status: str
    current_period_start: datetime | None
    current_period_end: datetime | None
    trial_end: datetime | None
    cancel_at_period_end: bool
    canceled_at: datetime | None
    updated_at: datetime  # provider-side time of this state (event time, or fetch time on reconcile)


@dataclass(frozen=True)
class SyncResult:
    subscription: Subscription | None
    previous_status: str | None
    applied: bool


def upsert(*, provider: str, state: ProviderSubscription) -> SyncResult:
    """Insert or update; an older provider state than the stored one is ignored (out-of-order events)."""
    with transaction.atomic():
        sub = (
            Subscription.objects.select_for_update()
            .filter(provider=provider, provider_subscription_ref=state.ref)
            .first()
        )
        if sub is not None and state.updated_at < sub.provider_updated_at:
            return SyncResult(sub, sub.status, applied=False)
        previous = sub.status if sub else None
        if sub is None:
            if state.price is None or state.price.plan.current_version_id is None:
                return SyncResult(None, None, applied=False)  # nothing we sell; ignored
            sub = Subscription(provider=provider, provider_subscription_ref=state.ref, user_id=state.user_id,
                               plan_version_id=state.price.plan.current_version_id, price=state.price)  # fmt: skip
        elif state.price is not None and state.price.pk != sub.price_id:
            # a plan change: the subscriber moves to the new plan's current version
            sub.price = state.price
            sub.plan_version_id = state.price.plan.current_version_id  # type: ignore[assignment]  # checked above
        sub.status = state.status
        sub.current_period_start, sub.current_period_end = state.current_period_start, state.current_period_end
        sub.trial_end, sub.cancel_at_period_end, sub.canceled_at = (
            state.trial_end,
            state.cancel_at_period_end,
            state.canceled_at,
        )
        sub.provider_updated_at = state.updated_at
        sub.save()
    if previous != sub.status:
        record_audit(action="subscription.status_changed", target_type="subscriptions.subscription",
                     target_public_id=sub.public_id, actor_type="PROVIDER", before={"status": previous},
                     after={"status": sub.status})  # fmt: skip
    selectors.invalidate_subject(Subject(SubjectType.USER, sub.user_id))
    return SyncResult(sub, previous, applied=True)


__all__ = ["ProviderSubscription", "SubscriptionStatus", "SyncResult", "upsert"]
