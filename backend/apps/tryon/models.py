"""docs/04 §7 (ADR-012): live try-on runs in the browser; the server keeps sessions, settings and QA records only.
No image, video or landmark data is ever stored here."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.enums import SubjectType
from apps.core.models import BaseModel, PublicIdMixin

from .enums import AlignmentReason, DeviceClass, FailureReason, SessionStatus, Tier


def default_anchor_points() -> dict:
    """Anchor positions in the MediaPipe canonical face model (millimetres; +Y up, +Z out of the face)."""
    return {
        "NOSE_BRIDGE": [0.0, 32.7, 52.4],
        "EARLOBE_LEFT": [-78.0, -18.0, -35.0],
        "EARLOBE_RIGHT": [78.0, -18.0, -35.0],
        "NECK_BASE": [0.0, -150.0, -10.0],
    }


def default_head_size() -> list:
    return [152.0, 230.0, 200.0]  # width, height, depth of the HEAD_V1 occluder


def default_head_centre() -> list:
    return [0.0, 10.0, -25.0]


def default_wrist_size() -> list:
    return [62.0, 45.0]  # width, thickness of the HAND_V1 occluder at the wrist


class LiveSettings(models.Model):
    """Singleton (pk=1): live try-on tuning (docs/08 §5), edited in 3D assets → Live try-on settings."""

    stable_frames = models.PositiveSmallIntegerField(default=15)  # frames tracked before /rendered (F2)
    min_confidence = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.50"))
    fps_floor = models.PositiveSmallIntegerField(default=24)
    low_fps_seconds = models.PositiveSmallIntegerField(default=3)
    smoothing_min_cutoff = models.DecimalField(max_digits=5, decimal_places=3, default=Decimal("1.000"))
    smoothing_beta = models.DecimalField(max_digits=5, decimal_places=3, default=Decimal("10.000"))
    camera_fov_deg = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("63.0"))
    face_model_url = models.URLField(max_length=300, blank=True)  # blank = the copy shipped with the site
    hand_model_url = models.URLField(max_length=300, blank=True)
    anchor_points = models.JSONField(default=default_anchor_points)
    head_size_mm = models.JSONField(default=default_head_size)
    head_centre_mm = models.JSONField(default=default_head_centre)
    wrist_size_mm = models.JSONField(default=default_wrist_size)
    finger_width_mm = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("18.0"))
    abandon_minutes = models.PositiveSmallIntegerField(default=30)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="live_settings_singleton")]

    def __str__(self):
        return "Live try-on settings"


class TryOnSession(PublicIdMixin, BaseModel):
    """docs/04 TryOnSession (prefix `tss`): one live mirror visit; STARTED holds a TRYON_LIVE reservation."""

    PUBLIC_ID_PREFIX = "tss"

    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    variant = models.ForeignKey("catalog.Variant", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    asset_version = models.ForeignKey("assets.AssetVersion", null=True, blank=True, on_delete=models.SET_NULL,
                                      related_name="+")  # fmt: skip
    kind = models.CharField(max_length=10)
    mode = models.CharField(max_length=16)
    device_class = models.CharField(max_length=7, choices=DeviceClass.choices)
    tier = models.CharField(max_length=4, choices=Tier.choices, blank=True)
    consent = models.ForeignKey("accounts.ConsentRecord", on_delete=models.PROTECT, related_name="+")
    reservation_id = models.CharField(max_length=40)
    idempotency_key = models.CharField(max_length=120, unique=True)
    status = models.CharField(max_length=9, choices=SessionStatus.choices, default=SessionStatus.STARTED)
    failure_reason = models.CharField(max_length=18, choices=FailureReason.choices, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    rendered_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    startup_ms = models.PositiveIntegerField(null=True, blank=True)
    avg_fps = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "started_at"]), models.Index(fields=["subject_type", "subject_id"])]

    def __str__(self):
        return self.public_id


class DeviceCheck(BaseModel):
    """P7-T11: one signed row of the device QA matrix for a published asset version (no images)."""

    asset_version = models.ForeignKey("assets.AssetVersion", on_delete=models.CASCADE, related_name="device_checks")
    device_class = models.CharField(max_length=7, choices=DeviceClass.choices)
    device_name = models.CharField(max_length=80)  # e.g. "iPhone 13 / Safari 17"
    results = models.JSONField(default=dict)  # DEVICE_CHECKS key → bool
    measured_fps = models.DecimalField(max_digits=5, decimal_places=1, null=True, blank=True)
    passed = models.BooleanField(default=False)
    notes = models.TextField(blank=True)
    checked_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")

    class Meta:
        ordering = ["-created_at"]


class AlignmentReport(BaseModel):
    """P7-T11: a shopper's "doesn't fit right" report — asset version + device class only, never an image."""

    asset_version = models.ForeignKey("assets.AssetVersion", on_delete=models.CASCADE, related_name="alignment_reports")
    device_class = models.CharField(max_length=7, choices=DeviceClass.choices)
    reason = models.CharField(max_length=12, choices=AlignmentReason.choices)
    subject_hash = models.CharField(max_length=64, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")  # fmt: skip

    class Meta:
        ordering = ["-created_at"]
