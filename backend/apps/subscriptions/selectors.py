"""Read side of plans and access (ADR-016). Every access decision starts from `effective_plan_version`."""

from collections.abc import Sequence
from datetime import datetime, timedelta

from django.core.cache import cache
from django.db.models import Prefetch, Q
from django.utils import timezone

from apps.catalog import selectors as catalog_selectors
from apps.core.enums import SubjectType
from apps.core.subjects import Subject
from apps.localization.enums import TranslationStatus

from .enums import ACCESSIBLE, Audience, PlanStatus, PriceStatus, SubscriptionStatus, VersionStatus
from .models import (
    AccessOverride,
    FeatureDefinition,
    Plan,
    PlanEntitlement,
    PlanPrice,
    PlanTranslation,
    PlanVersion,
    Subscription,
    UsageCounter,
)

CACHE_TTL = 300
GENERATION_KEY = "subscriptions:generation"  # bumped on every publish: all cached decisions are dropped


def _generation() -> int:
    return cache.get(GENERATION_KEY, 0)


def _subject_key(subject: Subject) -> str:
    return f"subscriptions:plan:{_generation()}:{subject.type}:{subject.id}"


def invalidate_all() -> None:
    cache.set(GENERATION_KEY, _generation() + 1, None)


def invalidate_subject(subject: Subject) -> None:
    cache.delete(_subject_key(subject))


def grace_days() -> int:
    return catalog_selectors.site_settings().past_due_grace_days


def _accessible(sub: Subscription, at: datetime) -> bool:
    if sub.status not in ACCESSIBLE:
        return False
    if sub.status == SubscriptionStatus.PAST_DUE:
        due = sub.current_period_end or sub.provider_updated_at
        return at <= due + timedelta(days=grace_days())
    return sub.current_period_end is None or at <= sub.current_period_end + timedelta(days=grace_days())


def active_subscription(user_id: int, at: datetime | None = None) -> Subscription | None:
    """Newest subscription that still gives the paid plan (docs/04 §6 ACCESSIBLE + grace)."""
    at = at or timezone.now()
    rows = Subscription.objects.filter(user_id=user_id, status__in=ACCESSIBLE).select_related("plan_version__plan")
    return next((sub for sub in rows.order_by("-created_at") if _accessible(sub, at)), None)


def _audience_version(audience: str, at: datetime | None) -> PlanVersion | None:
    plan = Plan.objects.filter(audience=audience, status=PlanStatus.ACTIVE).first()
    if plan is None:
        return None
    if at is None:
        return plan.current_version
    published = (VersionStatus.PUBLISHED, VersionStatus.SUPERSEDED)
    return plan.versions.filter(status__in=published, effective_from__lte=at).order_by("-effective_from").first()


def effective_plan_version(*, subject: Subject, at: datetime | None = None) -> PlanVersion | None:
    """Guest → GUEST plan; user → accessible subscription's version, else the FREE plan (docs/04 §6).
    `at` (preview for a date) reads published history instead of the cache."""
    if at is None:
        cached = cache.get(_subject_key(subject))
        if cached is not None:
            return PlanVersion.objects.select_related("plan").filter(pk=cached).first()
    if subject.type == SubjectType.GUEST:
        version = _audience_version(Audience.GUEST, at)
    else:
        sub = active_subscription(subject.id, at)
        version = sub.plan_version if sub else _audience_version(Audience.FREE, at)
    if version is not None and at is None:
        cache.set(_subject_key(subject), version.pk, CACHE_TTL)
    return PlanVersion.objects.select_related("plan").get(pk=version.pk) if version else None


def version_entitlements(version: PlanVersion) -> dict[str, PlanEntitlement]:
    """Published versions never change, so their entitlements are cached by version id."""
    key = f"subscriptions:entitlements:{version.pk}:{version.status}"
    rows = cache.get(key) if version.status != VersionStatus.DRAFT else None
    if rows is None:
        rows = {row.feature.key: row for row in version.entitlements.select_related("feature")}
        if version.status != VersionStatus.DRAFT:
            cache.set(key, rows, None)
    return rows


def features() -> dict[str, FeatureDefinition]:
    return {row.key: row for row in FeatureDefinition.objects.all()}


def active_override(user_id: int, feature: str, at: datetime) -> AccessOverride | None:
    return (
        AccessOverride.objects.filter(user_id=user_id, feature__key=feature, expires_at__gt=at)
        .order_by("-created_at")
        .first()
    )


def brand_or_category_override(user_id: int, *, brand=None, category=None, at: datetime) -> bool:
    rows = AccessOverride.objects.filter(user_id=user_id, expires_at__gt=at)
    q = Q()
    if brand is not None:
        q |= Q(brand=brand)
    if category is not None:
        q |= Q(category=category)
    return bool(q) and rows.filter(q).exists()


def counter(subject: Subject, feature: str, window_start: datetime) -> UsageCounter | None:
    return UsageCounter.objects.filter(
        subject_type=subject.type, subject_id=subject.id, feature__key=feature, window_start=window_start
    ).first()


def subject_counters(subject: Subject):
    return (
        UsageCounter.objects.filter(subject_type=subject.type, subject_id=subject.id)
        .select_related("feature")
        .order_by("feature__key", "-window_start")
    )


# --- Public plans (pricing page, GET /plans)


def _texts(plans: Sequence[Plan], languages: list[str]) -> None:
    """Translated name/tagline/bullets (ADR-026): the viewer's language, else the plan's own text."""
    rows = PlanTranslation.objects.filter(
        plan__in=plans, language__code__in=languages, status=TranslationStatus.PUBLISHED
    ).select_related("language")
    best: dict[int, PlanTranslation] = {}
    for row in sorted(rows, key=lambda r: languages.index(r.language.code), reverse=True):
        best[row.plan_id] = row
    for plan in plans:
        if (chosen := best.get(plan.pk)) is not None:
            plan.name = chosen.name
            plan.tagline, plan.bullets = chosen.tagline or plan.tagline, chosen.bullets or plan.bullets


def localize_plans(plans: Sequence[Plan], languages: list[str]) -> None:
    _texts(plans, languages)


def public_plans(languages: list[str]) -> list[Plan]:
    """FREE and PAID plans marked public, with a published version; prices ACTIVE only."""
    plans: list[Plan] = list(
        Plan.objects.filter(status=PlanStatus.ACTIVE, is_public=True, audience__in=[Audience.FREE, Audience.PAID])
        .exclude(current_version=None)
        .select_related("current_version")
        .prefetch_related(
            Prefetch("prices", queryset=PlanPrice.objects.filter(status=PriceStatus.ACTIVE), to_attr="active_prices"),
            Prefetch(
                "current_version__entitlements",
                queryset=PlanEntitlement.objects.select_related("feature").order_by("feature__key"),
            ),
        )
        .order_by("rank", "code")
    )
    _texts(plans, languages)
    return plans


def price(public_id: str) -> PlanPrice | None:
    return (
        PlanPrice.objects.filter(public_id=public_id, status=PriceStatus.ACTIVE, plan__status=PlanStatus.ACTIVE)
        .exclude(plan__current_version=None)
        .select_related("plan__current_version")
        .first()
    )


def price_by_ref(provider: str, ref: str) -> PlanPrice | None:
    return PlanPrice.objects.filter(provider=provider, provider_price_ref=ref).select_related("plan").first()


def subscription_by_ref(provider: str, ref: str) -> Subscription | None:
    return Subscription.objects.filter(provider=provider, provider_subscription_ref=ref).first()


def user_subscriptions(user_id: int):
    return Subscription.objects.filter(user_id=user_id).select_related("plan_version__plan", "price")


def open_subscriptions(provider: str):
    """Subscriptions reconciliation re-reads from the provider (everything not finally canceled)."""
    return Subscription.objects.filter(provider=provider).exclude(status=SubscriptionStatus.CANCELED)


# --- Console


def console_plans():
    return Plan.objects.select_related("current_version").order_by("audience", "rank", "code")


def console_plan(public_id: str) -> Plan | None:
    return Plan.objects.filter(public_id=public_id).select_related("current_version").first()


def console_version(public_id: str) -> PlanVersion | None:
    return PlanVersion.objects.filter(public_id=public_id).select_related("plan").first()


def draft_version(plan: Plan) -> PlanVersion | None:
    return plan.versions.filter(status=VersionStatus.DRAFT).first()


def console_subscriptions(*, status: str = "", search: str = ""):
    rows = Subscription.objects.select_related("user", "plan_version__plan", "price").order_by("-created_at")
    if status:
        rows = rows.filter(status=status)
    if search := search.strip():
        rows = rows.filter(Q(user__email__icontains=search) | Q(provider_subscription_ref=search))
    return rows


def plan_translation(plan: Plan, language) -> PlanTranslation | None:
    return PlanTranslation.objects.filter(plan=plan, language=language).select_related("language").first()
