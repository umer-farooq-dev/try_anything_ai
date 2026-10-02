"""ADR-016: one server-side answer to "may this subject use this feature now?" for web and app alike."""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from django.db.models import Min, Sum
from django.utils import timezone

from apps.core.enums import SubjectType
from apps.core.subjects import Subject

from .. import selectors
from ..enums import FeatureType, LedgerEntry, ResetPeriod
from ..models import PlanVersion, UsageCounter, UsageLedger

# Fixed window starts for periods that never reset (the rolling one is measured from the ledger).
LIFETIME = datetime(2000, 1, 1, tzinfo=UTC)
ROLLING = datetime(2000, 1, 2, tzinfo=UTC)


@dataclass
class Decision:
    feature: str
    allowed: bool
    code: str | None = None  # error code when not allowed
    value: dict = field(default_factory=dict)
    reset_period: str = ResetPeriod.NONE
    unlimited: bool = False
    limit: int | None = None
    used: int = 0
    reserved: int = 0
    resets_at: datetime | None = None
    plan_version: PlanVersion | None = None
    mode: str = ""  # try-on mode override from brand/category access

    @property
    def remaining(self) -> int | None:
        return None if self.unlimited or self.limit is None else max(self.limit - self.used - self.reserved, 0)

    def as_dict(self) -> dict[str, Any]:
        return {
            "allowed": self.allowed,
            "value": self.value,
            "reset_period": self.reset_period,
            "limit": None if self.unlimited else self.limit,
            "unlimited": self.unlimited,
            "used": self.used,
            "reserved": self.reserved,
            "remaining": self.remaining,
            "resets_at": self.resets_at,
        }


def window(subject: Subject, period: str, at: datetime) -> tuple[datetime, datetime | None]:
    """The counter window for a reset period at `at` (UTC calendar windows; billing cycle from the subscription)."""
    if period == ResetPeriod.ROLLING_24H:
        return ROLLING, None
    if period == ResetPeriod.DAILY:
        start = at.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
        return start, start + timedelta(days=1)
    if period == ResetPeriod.BILLING_CYCLE and subject.type == SubjectType.USER:
        sub = selectors.active_subscription(subject.id, at)
        if sub and sub.current_period_start and sub.current_period_end:
            return sub.current_period_start, sub.current_period_end
    if period in (ResetPeriod.MONTHLY, ResetPeriod.BILLING_CYCLE):
        start = at.astimezone(UTC).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return start, (start + timedelta(days=32)).replace(day=1)
    return LIFETIME, None


def usage(counter: UsageCounter | None, period: str, at: datetime) -> tuple[int, int, datetime | None]:
    """(used, reserved, rolling reset time). Rolling 24 h counts commits of the last 24 h from the ledger."""
    if counter is None:
        return 0, 0, None
    if period != ResetPeriod.ROLLING_24H:
        return counter.consumed, counter.reserved, None
    recent = UsageLedger.objects.filter(
        counter=counter, entry_type=LedgerEntry.COMMIT, created_at__gt=at - timedelta(hours=24)
    ).aggregate(total=Sum("amount"), oldest=Min("created_at"))
    oldest = recent["oldest"]
    return recent["total"] or 0, counter.reserved, oldest + timedelta(hours=24) if oldest else None


def _denied(feature: str, version, code: str = "ENTITLEMENT_DENIED") -> Decision:
    return Decision(feature=feature, allowed=False, code=code, plan_version=version)


def _scope_allowed(version: PlanVersion, subject: Subject, *, brand, category, at) -> tuple[bool, str]:
    """docs/04: no access rows of a type = all; else only allowed rows (a category row covers its subtree)."""
    mode = ""
    if subject.type == SubjectType.USER and selectors.brand_or_category_override(
        subject.id, brand=brand, category=category, at=at
    ):
        return True, mode
    if brand is not None:
        rows = {row.brand_id: row for row in version.brand_access.all()}
        if rows:
            row = rows.get(brand.pk)
            if row is None or not row.allowed:
                return False, mode
            mode = row.mode_override or mode
    if category is not None:
        category_rows = list(version.category_access.select_related("category"))
        if category_rows:
            path = category.path
            matches = [r for r in category_rows if path == r.category.path or path.startswith(r.category.path + "/")]
            best = max(matches, key=lambda r: len(r.category.path), default=None)
            if best is None or not best.allowed:
                return False, mode
            mode = best.mode_override or mode
    return True, mode


def decide(
    *,
    subject: Subject,
    feature: str,
    brand=None,
    category=None,
    mode: str | None = None,
    at: datetime | None = None,
    version: PlanVersion | None = None,
) -> Decision:
    """The access decision (ADR-016). `version` evaluates a specific (e.g. draft) version — console preview."""
    history_at, at = at, at or timezone.now()  # an explicit date reads published history (preview)
    version = version or selectors.effective_plan_version(subject=subject, at=history_at)
    if version is None:
        return _denied(feature, None)
    entitlement = selectors.version_entitlements(version).get(feature)
    if entitlement is None:
        return _denied(feature, version)
    value, period = dict(entitlement.value), entitlement.reset_period
    if subject.type == SubjectType.USER and (override := selectors.active_override(subject.id, feature, at)):
        value = dict(override.value) or value
    allowed_scope, mode_override = _scope_allowed(version, subject, brand=brand, category=category, at=at)
    if not allowed_scope:
        return _denied(feature, version)
    decision = Decision(feature=feature, allowed=True, value=value, reset_period=period, plan_version=version,
                        mode=mode_override)  # fmt: skip
    kind = entitlement.feature.data_type
    if kind == FeatureType.BOOLEAN:
        decision.allowed = bool(value.get("enabled"))
        decision.code = None if decision.allowed else "ENTITLEMENT_DENIED"
    elif kind == FeatureType.COUNT:
        decision.unlimited = bool(value.get("unlimited"))
        decision.limit = None if decision.unlimited else int(value.get("limit", 0))
        start, end = window(subject, period, at)
        decision.used, decision.reserved, rolling_reset = usage(selectors.counter(subject, feature, start), period, at)
        decision.resets_at = rolling_reset or end
        if not decision.unlimited and (decision.remaining or 0) < 1:
            decision.allowed = False
            if decision.limit == 0:
                decision.code = (
                    "GUEST_LIMIT_SIGNUP_REQUIRED" if subject.type == SubjectType.GUEST else "ENTITLEMENT_DENIED"
                )
            else:
                decision.code = "GUEST_LIMIT_SIGNUP_REQUIRED" if subject.type == SubjectType.GUEST else "QUOTA_EXCEEDED"
    return decision


def summary(*, subject: Subject, at: datetime | None = None, version: PlanVersion | None = None) -> dict:
    """Every feature of the subject's plan: `/me/entitlements`, the dashboard and the console preview."""
    history_at, at = at, at or timezone.now()
    version = version or selectors.effective_plan_version(subject=subject, at=history_at)
    features = sorted(selectors.version_entitlements(version)) if version else []
    return {
        "plan_version": version,
        "features": {key: decide(subject=subject, feature=key, at=at, version=version) for key in features},
        "brands": "ALL" if version is None or not version.brand_access.exists()
        else [row.brand.slug for row in version.brand_access.filter(allowed=True).select_related("brand")],
        "categories": "ALL" if version is None or not version.category_access.exists()
        else [row.category.path for row in version.category_access.filter(allowed=True).select_related("category")],
    }  # fmt: skip
