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
