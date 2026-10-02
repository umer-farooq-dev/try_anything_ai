"""Console plan editing (P5-T05): drafts are edited, previewed, then published (immutable from then on)."""

from decimal import Decimal, InvalidOperation

from django.db import transaction
from django.utils import timezone

from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.localization import selectors as l10n

from .. import selectors
from ..enums import Audience, FeatureType, Interval, PlanStatus, PriceStatus, ResetPeriod, VersionStatus
from ..features import FEATURES, SEED_PLANS
from ..models import (
    FeatureDefinition,
    Plan,
    PlanBrandAccess,
    PlanCategoryAccess,
    PlanEntitlement,
    PlanPrice,
    PlanVersion,
)


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action: str, obj, actor, *, before=None, after=None, request=None) -> None:
    record_audit(action=action, target_type=obj._meta.label_lower, target_public_id=getattr(obj, "public_id", ""),
                 actor=actor, before=before, after=after, request=request)  # fmt: skip


# --- Seeds (P5-T02): run on every migrate, never overwrite what staff changed


def sync_features() -> None:
    for key, (data_type, unit) in FEATURES.items():
        FeatureDefinition.objects.update_or_create(key=key, defaults={"data_type": data_type, "unit": unit})


def seed_plans() -> None:
    sync_features()
    features = selectors.features()
    for code, spec in SEED_PLANS.items():
        if Plan.objects.filter(code=code).exists():
            continue
        if spec["audience"] != Audience.PAID and Plan.objects.filter(audience=spec["audience"]).exists():
            continue
        with transaction.atomic():
            plan = Plan.objects.create(code=code, name=spec["name"], audience=spec["audience"],
                                       is_public=spec.get("is_public", False))  # fmt: skip
            version = PlanVersion.objects.create(plan=plan, version=1)
            for key, value, period in spec["entitlements"]:
                PlanEntitlement.objects.create(plan_version=version, feature=features[key], value=value,
                                               reset_period=period)  # fmt: skip
            if spec["publish"]:
                now = timezone.now()
                version.status, version.published_at, version.effective_from = VersionStatus.PUBLISHED, now, now
                version.save()
                plan.current_version = version
                plan.save(update_fields=["current_version", "updated_at"])


# --- Plans


def save_plan(
    *,
    plan: Plan | None = None,
    code: str = "",
    name: str,
    tagline: str,
    bullets: str,
    audience: str = Audience.PAID,
    is_public: bool,
    rank: int,
    trial_days: int,
    status: str = PlanStatus.ACTIVE,
    actor,
    request=None,
) -> Plan:
    name, tagline = name.strip(), tagline.strip()
    if not name or len(name) > 80:
        raise _invalid("name")
    if len(tagline) > 160:
        raise _invalid("tagline")
    if not 0 <= trial_days <= 365:
        raise _invalid("trial_days")
    if status not in PlanStatus.values:
        raise _invalid("status")
    creating = plan is None
    if creating:
        if audience not in Audience.values:
            raise _invalid("audience")
        if not code or Plan.objects.filter(code=code).exists():
            raise _invalid("code", "taken" if code else "required")
        if audience != Audience.PAID and Plan.objects.filter(audience=audience, status=PlanStatus.ACTIVE).exists():
            raise _invalid("audience", "one_active_guest_free")
        plan = Plan(code=code, audience=audience)
    assert plan is not None
    if plan.audience != Audience.PAID and status != PlanStatus.ACTIVE:
        raise _invalid("status", "guest_free_stay_active")
    before = {"name": plan.name, "is_public": plan.is_public, "rank": plan.rank, "status": plan.status}
    plan.name, plan.tagline, plan.bullets = name, tagline, bullets.strip()
    plan.is_public, plan.rank, plan.trial_days, plan.status = is_public, rank, trial_days, status
    plan.save()
    if creating:
        PlanVersion.objects.create(plan=plan, version=1)
    after = {"name": plan.name, "is_public": plan.is_public, "rank": plan.rank, "status": plan.status}
    _audit("plan.created" if creating else "plan.updated", plan, actor, before=None if creating else before,
           after=after, request=request)  # fmt: skip
    selectors.invalidate_all()
    return plan


def new_draft(*, plan: Plan, actor, request=None) -> PlanVersion:
    """The open draft, or a copy of the current version as the next version number."""
    if draft := selectors.draft_version(plan):
        return draft
    with transaction.atomic():
        source = plan.current_version
        last = plan.versions.order_by("-version").first()
        draft = PlanVersion.objects.create(plan=plan, version=(last.version if last else 0) + 1)
        if source is not None:
            PlanEntitlement.objects.bulk_create(
                PlanEntitlement(plan_version=draft, feature_id=e.feature_id, value=e.value, reset_period=e.reset_period)
                for e in source.entitlements.all()
            )
            PlanBrandAccess.objects.bulk_create(
                PlanBrandAccess(
                    plan_version=draft, brand_id=a.brand_id, allowed=a.allowed, mode_override=a.mode_override
                )
                for a in source.brand_access.all()
            )
            PlanCategoryAccess.objects.bulk_create(
                PlanCategoryAccess(
                    plan_version=draft, category_id=a.category_id, allowed=a.allowed, mode_override=a.mode_override
                )  # fmt: skip
                for a in source.category_access.all()
            )
    _audit("plan_version.drafted", draft, actor, after={"version": draft.version}, request=request)
    return draft


def _editable(version: PlanVersion) -> None:
    if version.status != VersionStatus.DRAFT:
        raise DomainError("CONFLICT", fields={"version": ["published_immutable"]})


def _touch(version: PlanVersion) -> None:
    version.previewed_at = None  # any edit needs a fresh preview before publishing
    version.save(update_fields=["previewed_at", "updated_at"])


def parse_value(data_type: str, raw: dict) -> dict:
    """Console form → stored value (docs/04 §6 schemas)."""
    if data_type == FeatureType.BOOLEAN:
        return {"enabled": bool(raw.get("enabled"))}
    if data_type == FeatureType.COUNT:
        if raw.get("unlimited"):
            return {"unlimited": True}
        try:
            limit = int(raw.get("limit", ""))
        except (TypeError, ValueError):
            raise _invalid("limit") from None
        if not 0 <= limit <= 1_000_000:
            raise _invalid("limit")
        return {"limit": limit}
    if data_type == FeatureType.DURATION_DAYS:
        try:
            days = int(raw.get("days", ""))
        except (TypeError, ValueError):
            raise _invalid("days") from None
        if not 0 <= days <= 3650:
            raise _invalid("days")
        return {"days": days}
    values = [v.strip() for v in str(raw.get("values", "")).replace("\n", ",").split(",") if v.strip()]
    return {"values": values}


def save_entitlement(*, version: PlanVersion, feature: str, raw: dict, reset_period: str, actor, request=None):
    _editable(version)
    definition = selectors.features().get(feature)
    if definition is None:
        raise _invalid("feature")
    if reset_period not in ResetPeriod.values or (
        definition.data_type != FeatureType.COUNT and reset_period != ResetPeriod.NONE
    ):
        raise _invalid("reset_period")
    value = parse_value(definition.data_type, raw)
    row, _ = PlanEntitlement.objects.update_or_create(
        plan_version=version, feature=definition, defaults={"value": value, "reset_period": reset_period}
    )
    _touch(version)
    _audit("plan_version.entitlement_saved", version, actor, after={feature: value, "reset": reset_period},
           request=request)  # fmt: skip
    return row


def remove_entitlement(*, version: PlanVersion, feature: str, actor, request=None) -> None:
    _editable(version)
    PlanEntitlement.objects.filter(plan_version=version, feature__key=feature).delete()
    _touch(version)
    _audit("plan_version.entitlement_removed", version, actor, before={"feature": feature}, request=request)


def set_brand_access(*, version: PlanVersion, brand, allowed: bool | None, actor, request=None) -> None:
    """allowed None removes the row (back to "all brands" when none is left)."""
    _editable(version)
    if allowed is None:
        PlanBrandAccess.objects.filter(plan_version=version, brand=brand).delete()
    else:
        PlanBrandAccess.objects.update_or_create(plan_version=version, brand=brand, defaults={"allowed": allowed})
    _touch(version)
    _audit("plan_version.brand_access", version, actor, after={"brand": brand.slug, "allowed": allowed},
           request=request)  # fmt: skip


def set_category_access(*, version: PlanVersion, category, allowed: bool | None, actor, request=None) -> None:
    _editable(version)
    if allowed is None:
        PlanCategoryAccess.objects.filter(plan_version=version, category=category).delete()
    else:
        PlanCategoryAccess.objects.update_or_create(
            plan_version=version, category=category, defaults={"allowed": allowed}
        )
    _touch(version)
    _audit("plan_version.category_access", version, actor, after={"category": category.path, "allowed": allowed},
           request=request)  # fmt: skip


def mark_previewed(*, version: PlanVersion) -> None:
    if version.status == VersionStatus.DRAFT:
        version.previewed_at = timezone.now()
        version.save(update_fields=["previewed_at", "updated_at"])


def publish_version(*, plan_version: PlanVersion, actor, request=None) -> PlanVersion:
    """docs/06: DRAFT → PUBLISHED (the previous one SUPERSEDED). Needs a preview after the last edit.
    Subscribers keep the version they bought until their subscription changes (docs/04 §6)."""
    version = plan_version
    _editable(version)
    if version.previewed_at is None:
        raise DomainError("VALIDATION_ERROR", fields={"version": ["preview_required"]})
    if not version.entitlements.exists():
        raise DomainError("VALIDATION_ERROR", fields={"version": ["no_entitlements"]})
    with transaction.atomic():
        plan = Plan.objects.select_for_update().get(pk=version.plan_id)
        previous = plan.current_version
        if previous is not None:
            previous.status = VersionStatus.SUPERSEDED
            previous.save(update_fields=["status", "updated_at"])
        now = timezone.now()
        version.status, version.published_at, version.effective_from = VersionStatus.PUBLISHED, now, now
        version.published_by = actor
        version.save()
        plan.current_version = version
        plan.save(update_fields=["current_version", "updated_at"])
    _audit("plan_version.published", version, actor, before={"version": previous.version if previous else None},
           after={"version": version.version}, request=request)  # fmt: skip
    selectors.invalidate_all()
    return version


# --- Prices (immutable; the provider reference is created by billing first)


def add_price(
    *,
    plan: Plan,
    amount: Decimal | str,
    currency: str,
    interval: str,
    interval_count: int,
    provider: str,
    provider_price_ref: str,
    actor,
    request=None,
) -> PlanPrice:
    validate_price(plan=plan, amount=amount, currency=currency, interval=interval, interval_count=interval_count)
    price = PlanPrice.objects.create(plan=plan, amount=Decimal(str(amount)), currency=currency.upper(),
                                     interval=interval, interval_count=interval_count, provider=provider,
                                     provider_price_ref=provider_price_ref)  # fmt: skip
    _audit("plan_price.created", price, actor, after={"amount": str(price.amount), "currency": price.currency,
           "interval": interval, "interval_count": interval_count}, request=request)  # fmt: skip
    return price


def validate_price(*, plan: Plan, amount, currency: str, interval: str, interval_count: int) -> None:
    if plan.audience != Audience.PAID:
        raise _invalid("plan", "not_paid")
    try:
        value = Decimal(str(amount))
    except InvalidOperation:
        raise _invalid("amount") from None
    if value <= 0 or value.as_tuple().exponent < -2:  # type: ignore[operator]
        raise _invalid("amount")
    currencies = l10n.currencies()
    if currency.upper() not in currencies or not currencies[currency.upper()].enabled:
        raise _invalid("currency", "unknown_currency")
    if interval not in Interval.values or not 1 <= interval_count <= 12:
        raise _invalid("interval")


def retire_price(*, price: PlanPrice, actor, request=None) -> PlanPrice:
    if price.status == PriceStatus.RETIRED:
        return price
    PlanPrice.objects.filter(pk=price.pk).update(status=PriceStatus.RETIRED, updated_at=timezone.now())
    price.status = PriceStatus.RETIRED
    _audit("plan_price.retired", price, actor, request=request)
    return price
