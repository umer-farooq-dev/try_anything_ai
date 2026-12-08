"""Ingestion (docs/04 §4, ADR-011). ImportSnapshot and CatalogAlert arrive with P3-T16 / P3-T18 (ADR-028)."""

from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel, ImmutableModel, PublicIdMixin

from .enums import (
    AlertKind,
    DeadLetterReason,
    DeadLetterStatus,
    RunKind,
    RunStatus,
    ShipScope,
    SourceStatus,
    SourceType,
)


def default_counts() -> dict:
    return dict.fromkeys((
        "fetched", "parsed", "created", "updated", "unchanged", "dead_lettered", "hidden_stale",
        "media_checked", "media_removed", "media_failed",
    ), 0)  # fmt: skip


def default_http_stats() -> dict:
    return dict.fromkeys(("2xx", "3xx", "403", "404", "429", "5xx"), 0)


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
    connector_version = models.CharField(max_length=40, default="1", blank=True)
    last_verified_at = models.DateTimeField(null=True, blank=True)
    last_health_status = models.CharField(max_length=12, default="UNKNOWN", blank=True)
    last_health_detail = models.CharField(max_length=240, blank=True)
    schedule = models.JSONField(default=default_schedule)  # price_minutes >= 15 (validated in services)
    max_concurrency = models.SmallIntegerField(default=1)
    download_delay_s = models.DecimalField(max_digits=5, decimal_places=2, default=Decimal("2.0"))
    stale_after_hours = models.SmallIntegerField(default=48)
    credentials_encrypted = models.TextField(blank=True)  # feed/API key (core.crypto, ADR-031); never displayed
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
        permissions = [("takedown_merchantsource", "Take down a source or brand (F10; + re-auth)")]

    def __str__(self):
        return self.name

    @property
    def has_secret(self) -> bool:
        return bool(self.credentials_encrypted)


class SourcePolicy(BaseModel):
    """1-1 with MerchantSource. A source may run only while approved, not expired and catalog display allowed."""

    source = models.OneToOneField(MerchantSource, on_delete=models.CASCADE, related_name="policy")
    robots_reviewed_at = models.DateTimeField(null=True, blank=True)
    robots_allows = models.BooleanField(default=False)
    terms_url = models.URLField(max_length=1000, blank=True)
    terms_summary = models.TextField(blank=True)
    catalog_display_allowed = models.BooleanField(default=False)
    media_display_allowed = models.BooleanField(default=False)
    media_store_allowed = models.BooleanField(default=False)
    media_transform_allowed = models.BooleanField(default=False)  # 3D / VTON derivation
    affiliate_program = models.CharField(max_length=120, blank=True)
    evidence_object_key = models.CharField(max_length=300, blank=True)
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    expires_at = models.DateTimeField(null=True, blank=True)
    notes = models.TextField(blank=True)

    class Meta:
        verbose_name_plural = "source policies"
        permissions = [("approve_sourcepolicy", "Approve a source policy (Super Admin + re-auth)")]

    def __str__(self):
        return f"policy:{self.source_id}"


class ImportRun(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "run"

    source = models.ForeignKey(MerchantSource, on_delete=models.CASCADE, related_name="runs")
    kind = models.CharField(max_length=13, choices=RunKind.choices)
    status = models.CharField(max_length=9, choices=RunStatus.choices, default=RunStatus.QUEUED)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    counts = models.JSONField(default=default_counts)
    http_stats = models.JSONField(default=default_http_stats)
    error_summary = models.TextField(blank=True)
    celery_task_id = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [models.Index(fields=["source", "created_at"], name="run_source_created")]

    def __str__(self):
        return self.public_id


class SourceProductRecord(BaseModel, ImmutableModel):
    """What a source said about one variant, as normalized RawProductItem; identical re-fetches add nothing."""

    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="+")
    run = models.ForeignKey(ImportRun, on_delete=models.PROTECT, related_name="records")
    source_product_id = models.CharField(max_length=120)
    source_variant_id = models.CharField(max_length=120)
    url = models.URLField(max_length=2000)
    payload = models.JSONField()
    payload_hash = models.CharField(max_length=64)
    raw_object_key = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["source", "source_variant_id", "payload_hash"], name="record_source_variant_hash_unique"
            )
        ]

    def __str__(self):
        return f"{self.source_id}:{self.source_variant_id}"


class DeadLetterRecord(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "dlr"

    source = models.ForeignKey(MerchantSource, on_delete=models.CASCADE, related_name="dead_letters")
    run = models.ForeignKey(ImportRun, on_delete=models.CASCADE, related_name="dead_letters")
    record = models.ForeignKey(SourceProductRecord, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    reason_code = models.CharField(max_length=16, choices=DeadLetterReason.choices)
    detail = models.TextField(blank=True)
    status = models.CharField(max_length=8, choices=DeadLetterStatus.choices, default=DeadLetterStatus.OPEN)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "created_at"], name="deadletter_status_created")]

    def __str__(self):
        return self.public_id


class CategoryMapping(BaseModel):
    """A source's own category text → our Category (used by the category normalizer, P3-T03)."""

    source = models.ForeignKey(MerchantSource, on_delete=models.CASCADE, related_name="category_mappings")
    source_category = models.CharField(max_length=255)
    category = models.ForeignKey("catalog.Category", on_delete=models.PROTECT, related_name="+")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "source_category"], name="category_mapping_unique")]

    def __str__(self):
        return f"{self.source_id}:{self.source_category}"


class CatalogAlert(BaseModel):
    """ADR-028. P3-T08 raises SOURCE_PAUSED; the other rules and the console acknowledge screen are P3-T18."""

    source = models.ForeignKey(MerchantSource, on_delete=models.CASCADE, related_name="alerts")
    run = models.ForeignKey(ImportRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    kind = models.CharField(max_length=13, choices=AlertKind.choices)
    details = models.JSONField(default=dict, blank=True)
    offer = models.ForeignKey("catalog.Offer", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    acknowledged_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    acknowledged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["source", "acknowledged_at"], name="alert_source_acknowledged")]

    def __str__(self):
        return f"{self.kind}:{self.source_id}"


class ImportSnapshot(BaseModel):
    """ADR-028, immutable: the source's catalog state after a SUCCEEDED run, for last-good rollback.
    state = {"products": {public_id: status}, "offers": {public_id: {amount, currency, in_stock, is_stale}}}."""

    source = models.ForeignKey(MerchantSource, on_delete=models.CASCADE, related_name="snapshots")
    run = models.OneToOneField(ImportRun, on_delete=models.CASCADE, related_name="snapshot")
    state = models.JSONField()

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"snapshot:{self.run_id}"
