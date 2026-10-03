"""docs/04 §11: pseudonymous product events. Kept 13 months (docs/09 §2), dropped by partition later."""

from django.db import models

from apps.core.models import PublicIdMixin

from .enums import DeviceClass, EventName


class Event(PublicIdMixin, models.Model):
    PUBLIC_ID_PREFIX = "evt"

    event_id = models.UUIDField(unique=True)  # client-generated: a resent batch is stored once
    name = models.CharField(max_length=30, choices=EventName.choices)
    subject_hash = models.CharField(max_length=64, blank=True)
    session_id = models.CharField(max_length=40, blank=True)
    brand = models.ForeignKey("catalog.Brand", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    product = models.ForeignKey("catalog.Product", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    properties = models.JSONField(default=dict, blank=True)
    device_class = models.CharField(max_length=7, choices=DeviceClass.choices, default=DeviceClass.UNKNOWN)
    app_version = models.CharField(max_length=20, blank=True)
    occurred_at = models.DateTimeField()
    received_at = models.DateTimeField(auto_now_add=True, db_index=True)

    class Meta:
        indexes = [models.Index(fields=["name", "occurred_at"])]

    def __str__(self):
        return f"{self.name}:{self.event_id}"


class DailyFunnel(models.Model):
    """P10-T05: one row per product and UTC day, rebuilt by `analytics.build_funnel`. Views, VTON results and saves
    come from events (deduplicated by event_id); try-on starts/renders from live sessions; outbound clicks from
    AffiliateClick, so they reconcile exactly."""

    day = models.DateField()
    brand = models.ForeignKey("catalog.Brand", on_delete=models.CASCADE, related_name="+")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    views = models.PositiveIntegerField(default=0)
    tryon_starts = models.PositiveIntegerField(default=0)
    tryon_renders = models.PositiveIntegerField(default=0)
    vton_results = models.PositiveIntegerField(default=0)
    saves = models.PositiveIntegerField(default=0)
    outbound_clicks = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["day", "product"], name="funnel_day_product_unique")]
        indexes = [models.Index(fields=["brand", "day"])]

    def __str__(self):
        return f"{self.day}:{self.product_id}"
