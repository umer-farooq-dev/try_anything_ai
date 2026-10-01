from django.db import models


class SourceType(models.TextChoices):
    PARTNER_API = "PARTNER_API"
    BRAND_API = "BRAND_API"
    AFFILIATE_FEED = "AFFILIATE_FEED"
    ALLOWED_SCRAPE = "ALLOWED_SCRAPE"
    MANUAL = "MANUAL"


class SourceStatus(models.TextChoices):
    PROPOSED = "PROPOSED"
    POLICY_REVIEW = "POLICY_REVIEW"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    DISABLED = "DISABLED"
    TAKEN_DOWN = "TAKEN_DOWN"


class ShipScope(models.TextChoices):
    WORLDWIDE = "WORLDWIDE"
    LISTED = "LISTED"


class RunKind(models.TextChoices):
    PRICE_DELTA = "PRICE_DELTA"
    NEW_ARRIVALS = "NEW_ARRIVALS"
    FULL = "FULL"
    MEDIA_HEALTH = "MEDIA_HEALTH"
    MANUAL_UPLOAD = "MANUAL_UPLOAD"
    ROLLBACK = "ROLLBACK"


class RunStatus(models.TextChoices):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    SUCCEEDED = "SUCCEEDED"
    PARTIAL = "PARTIAL"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class DeadLetterReason(models.TextChoices):
    SCHEMA_INVALID = "SCHEMA_INVALID"
    MISSING_PRICE = "MISSING_PRICE"
    UNKNOWN_CATEGORY = "UNKNOWN_CATEGORY"
    UNKNOWN_CURRENCY = "UNKNOWN_CURRENCY"
    BAD_URL = "BAD_URL"
    MEDIA_FAILED = "MEDIA_FAILED"
    OTHER = "OTHER"


class DeadLetterStatus(models.TextChoices):
    OPEN = "OPEN"
    RESOLVED = "RESOLVED"
    IGNORED = "IGNORED"


class AlertKind(models.TextChoices):
    PRICE_SPIKE = "PRICE_SPIKE"
    CATALOG_DROP = "CATALOG_DROP"
    SOURCE_PAUSED = "SOURCE_PAUSED"
    SOURCE_STALE = "SOURCE_STALE"
