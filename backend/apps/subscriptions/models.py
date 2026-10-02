"""docs/04 §6: versioned plans, prices, subscriptions and atomic usage (ADR-016). No commercial value is in code."""

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.enums import SubjectType
from apps.core.models import BaseModel, ImmutableModel, PublicIdMixin
from apps.localization.models import TranslationRow

from .enums import (
    Audience,
    FeatureType,
    Interval,
    LedgerEntry,
    PlanStatus,
    PriceStatus,
    ResetPeriod,
    SubscriptionStatus,
    VersionStatus,
)


class FeatureDefinition(BaseModel):
    key = models.CharField(max_length=60, unique=True)
    data_type = models.CharField(max_length=13, choices=FeatureType.choices)
    unit = models.CharField(max_length=20, blank=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key


class Plan(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "pln"

    code = models.SlugField(max_length=40, unique=True)
    name = models.CharField(max_length=80)
    tagline = models.CharField(max_length=160, blank=True)  # docs/04 marketing.tagline
    bullets = models.TextField(blank=True)  # docs/04 marketing.bullets, one per line
    audience = models.CharField(max_length=5, choices=Audience.choices)
    is_public = models.BooleanField(default=False)  # listed on the pricing page / GET /plans
    rank = models.SmallIntegerField(default=0)
    trial_days = models.PositiveSmallIntegerField(default=0)
    status = models.CharField(max_length=8, choices=PlanStatus.choices, default=PlanStatus.ACTIVE)
    current_version = models.ForeignKey(
        "PlanVersion", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        ordering = ["rank", "code"]
        constraints = [
            models.UniqueConstraint(
                fields=["audience"],
                condition=Q(status=PlanStatus.ACTIVE, audience__in=[Audience.GUEST, Audience.FREE]),
                name="plan_one_active_guest_and_free",
            )
        ]
        permissions = [("publish_planversion", "Can publish a plan version")]

    def __str__(self):
        return self.code

    @property
    def bullet_list(self) -> list[str]:
        return [line.strip() for line in self.bullets.splitlines() if line.strip()]


class PlanTranslation(TranslationRow):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="translations")
    name = models.CharField(max_length=80)
    tagline = models.CharField(max_length=160, blank=True)
    bullets = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan", "language"], name="plan_translation_unique")]

    def __str__(self):
        return f"{self.plan_id}:{self.language_id}"


class PlanVersion(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "plv"

    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=VersionStatus.choices, default=VersionStatus.DRAFT)
    effective_from = models.DateTimeField(null=True, blank=True)
    previewed_at = models.DateTimeField(null=True, blank=True)  # reset on every draft edit; publish needs it
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["plan", "-version"]
        constraints = [models.UniqueConstraint(fields=["plan", "version"], name="plan_version_unique")]

    def __str__(self):
        return f"{self.plan_id} v{self.version}"


class PlanEntitlement(BaseModel):
    plan_version = models.ForeignKey(PlanVersion, on_delete=models.CASCADE, related_name="entitlements")
    feature = models.ForeignKey(FeatureDefinition, on_delete=models.PROTECT, related_name="+")
    value = models.JSONField()  # {"enabled"} | {"limit"} | {"unlimited": true} | {"days"} | {"values"}
    reset_period = models.CharField(max_length=13, choices=ResetPeriod.choices, default=ResetPeriod.NONE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan_version", "feature"], name="plan_entitlement_unique")]

    def __str__(self):
        return f"{self.plan_version_id}:{self.feature_id}"


class PlanBrandAccess(BaseModel):
    """No rows for a version = every published brand; rows = only the allowed ones."""

    plan_version = models.ForeignKey(PlanVersion, on_delete=models.CASCADE, related_name="brand_access")
    brand = models.ForeignKey("catalog.Brand", on_delete=models.CASCADE, related_name="+")
    allowed = models.BooleanField(default=True)
    mode_override = models.CharField(max_length=10, blank=True)  # catalog TryOnMode value

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan_version", "brand"], name="plan_brand_access_unique")]


class PlanCategoryAccess(BaseModel):
    """Like brand access; a row covers the category and everything under it."""

    plan_version = models.ForeignKey(PlanVersion, on_delete=models.CASCADE, related_name="category_access")
    category = models.ForeignKey("catalog.Category", on_delete=models.CASCADE, related_name="+")
    allowed = models.BooleanField(default=True)
    mode_override = models.CharField(max_length=10, blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan_version", "category"], name="plan_category_access_unique")]


class PlanPrice(PublicIdMixin, BaseModel):
    """Immutable: a new amount is a new price; old prices are RETIRED (subscribers keep theirs)."""

    PUBLIC_ID_PREFIX = "prc"

    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="prices")
    currency = models.CharField(max_length=3)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    interval = models.CharField(max_length=5, choices=Interval.choices, default=Interval.MONTH)
    interval_count = models.PositiveSmallIntegerField(default=1)
    provider = models.CharField(max_length=30)
    provider_price_ref = models.CharField(max_length=120, blank=True)
    status = models.CharField(max_length=7, choices=PriceStatus.choices, default=PriceStatus.ACTIVE)

    class Meta:
        ordering = ["plan", "interval", "amount"]

    def __str__(self):
        return f"{self.plan_id} {self.amount} {self.currency}/{self.interval}"


class Subscription(PublicIdMixin, BaseModel):
    """Local mirror of the provider's subscription; changed only from verified provider state (docs/06)."""

    PUBLIC_ID_PREFIX = "sub"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="subscriptions")
    plan_version = models.ForeignKey(PlanVersion, on_delete=models.PROTECT, related_name="+")
    price = models.ForeignKey(PlanPrice, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    provider = models.CharField(max_length=30)
    provider_subscription_ref = models.CharField(max_length=120)
    status = models.CharField(max_length=20, choices=SubscriptionStatus.choices)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    trial_end = models.DateTimeField(null=True, blank=True)
    cancel_at_period_end = models.BooleanField(default=False)
    canceled_at = models.DateTimeField(null=True, blank=True)
    provider_updated_at = models.DateTimeField()  # ordering guard: older provider state is ignored
    renewal_reminded_for = models.DateTimeField(null=True, blank=True)  # the period end a reminder was sent for

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "provider_subscription_ref"], name="subscription_ref_unique")
        ]

    def __str__(self):
        return self.public_id


class UsageCounter(BaseModel):
    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    feature = models.ForeignKey(FeatureDefinition, on_delete=models.PROTECT, related_name="+")
    window_start = models.DateTimeField()
    window_end = models.DateTimeField(null=True, blank=True)
    consumed = models.IntegerField(default=0)
    reserved = models.IntegerField(default=0)
    limit_snapshot = models.JSONField(default=dict, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["subject_type", "subject_id", "feature", "window_start"], name="usage_counter_window_unique"
            ),
            models.CheckConstraint(condition=Q(consumed__gte=0, reserved__gte=0), name="usage_counter_not_negative"),
        ]


class UsageLedger(PublicIdMixin, BaseModel, ImmutableModel):
    PUBLIC_ID_PREFIX = "ulg"

    counter = models.ForeignKey(UsageCounter, on_delete=models.PROTECT, related_name="entries")
    entry_type = models.CharField(max_length=7, choices=LedgerEntry.choices)
    amount = models.SmallIntegerField()
    reservation_id = models.CharField(max_length=40, db_index=True, blank=True)
    idempotency_key = models.CharField(max_length=100, unique=True)
    reference_type = models.CharField(max_length=40, blank=True)
    reference_public_id = models.CharField(max_length=40, blank=True)
    actor = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            # A reservation has one RESERVE and at most one COMMIT or RELEASE (docs/04 §6).
            models.UniqueConstraint(
                fields=["reservation_id"], condition=Q(entry_type=LedgerEntry.RESERVE), name="ledger_one_reserve"
            ),
            models.UniqueConstraint(
                fields=["reservation_id"],
                condition=Q(entry_type__in=[LedgerEntry.COMMIT, LedgerEntry.RELEASE]),
                name="ledger_one_close",
            ),
        ]


class AccessOverride(PublicIdMixin, BaseModel):
    """Extra access for one user until expires_at (support goodwill, testing); replaces the plan value."""

    PUBLIC_ID_PREFIX = "ovr"

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="access_overrides")
    feature = models.ForeignKey(FeatureDefinition, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    brand = models.ForeignKey("catalog.Brand", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    category = models.ForeignKey("catalog.Category", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    value = models.JSONField(default=dict, blank=True)
    reason = models.TextField()
    expires_at = models.DateTimeField()
    granted_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
