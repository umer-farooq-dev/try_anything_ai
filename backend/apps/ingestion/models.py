"""Ingestion (docs/04 §4). P3-T01 adds MerchantSource (catalog variants/offers point at it); the rest is P3-T02."""

from decimal import Decimal

from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel, PublicIdMixin

from .enums import ShipScope, SourceStatus, SourceType


def default_schedule() -> dict:
    return {"price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7}


class MerchantSource(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "src"

    brand = models.ForeignKey("catalog.Brand", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    type = models.CharField(max_length=14, choices=SourceType.choices)
    status = models.CharField(max_length=13, choices=SourceStatus.choices, default=SourceStatus.PROPOSED)
    base_url = models.URLField()
    allowed_domains = ArrayField(models.CharField(max_length=255), default=list, blank=True)
    spider_name = models.CharField(max_length=80, blank=True)
    js_rendered_patterns = ArrayField(models.CharField(max_length=255), default=list, blank=True)
    adapter = models.CharField(max_length=80, blank=True)
    schedule = models.JSONField(default=default_schedule)  # price_minutes >= 15 (validated in services)
    max_concurrency = models.SmallIntegerField(default=1)
    download_delay_s = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("2.0"))
    stale_after_hours = models.SmallIntegerField(default=48)
    credentials_ref = models.CharField(max_length=200, blank=True)  # secret manager reference only
    last_cursor = models.JSONField(null=True, blank=True)
    consecutive_failures = models.SmallIntegerField(default=0)
    paused_reason = models.CharField(max_length=200, blank=True)
    migrated_to = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    price_change_alert_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("50"))
    catalog_drop_alert_percent = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("30"))
    content_language = models.CharField(max_length=35, default="en")  # Language.code of imported text
    ship_scope = models.CharField(max_length=9, choices=ShipScope.choices, default=ShipScope.LISTED)
    ship_countries = ArrayField(models.CharField(max_length=2), default=list, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(max_concurrency__gte=1) & Q(max_concurrency__lte=2), name="source_concurrency_1_2"
            ),
            models.CheckConstraint(condition=Q(download_delay_s__gte=Decimal("2.0")), name="source_delay_min_2s"),
        ]
        indexes = [GinIndex(fields=["ship_countries"], name="source_ship_countries")]

    def __str__(self):
        return self.name
