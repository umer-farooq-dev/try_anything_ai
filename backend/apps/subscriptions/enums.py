from django.db import models


class FeatureType(models.TextChoices):
    BOOLEAN = "BOOLEAN"
    COUNT = "COUNT"
    ALLOWLIST = "ALLOWLIST"
    DURATION_DAYS = "DURATION_DAYS"


class Audience(models.TextChoices):
    GUEST = "GUEST"
    FREE = "FREE"
    PAID = "PAID"


class PlanStatus(models.TextChoices):
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class VersionStatus(models.TextChoices):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"
    SUPERSEDED = "SUPERSEDED"


class ResetPeriod(models.TextChoices):
    NONE = "NONE"
    ROLLING_24H = "ROLLING_24H"
    DAILY = "DAILY"
    MONTHLY = "MONTHLY"
    BILLING_CYCLE = "BILLING_CYCLE"


class Interval(models.TextChoices):
    MONTH = "MONTH"
    YEAR = "YEAR"


class PriceStatus(models.TextChoices):
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"


class SubscriptionStatus(models.TextChoices):
    TRIALING = "TRIALING"
    ACTIVE = "ACTIVE"
    PAST_DUE = "PAST_DUE"
    SUSPENDED = "SUSPENDED"
    CANCEL_AT_PERIOD_END = "CANCEL_AT_PERIOD_END"
    CANCELED = "CANCELED"
    INCOMPLETE = "INCOMPLETE"


# docs/04 §6: these statuses keep the paid plan (PAST_DUE only within SiteSetting.past_due_grace_days).
ACCESSIBLE = (
    SubscriptionStatus.TRIALING,
    SubscriptionStatus.ACTIVE,
    SubscriptionStatus.PAST_DUE,
    SubscriptionStatus.CANCEL_AT_PERIOD_END,
)


class LedgerEntry(models.TextChoices):
    RESERVE = "RESERVE"
    COMMIT = "COMMIT"
    RELEASE = "RELEASE"
    GRANT = "GRANT"
    ADJUST = "ADJUST"
