"""docs/04 §5 (ADR-013): AI 3D Asset Factory. Every number and rule here is edited in the console."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.models import BaseModel, ImmutableModel, PublicIdMixin

from .enums import (
    Anchor,
    AssetFormat,
    AssetStatus,
    JobError,
    JobStatus,
    ModelPurpose,
    Occluder,
    Origin,
    ReviewDecision,
    ScaleAxis,
    VersionState,
)


class AssetSettings(models.Model):
    """Singleton (pk=1): budgets and validator limits (docs/10 §1), edited in Assets → Settings."""

    triangles_low = models.PositiveIntegerField(default=30_000)
    triangles_high = models.PositiveIntegerField(default=80_000)
    bytes_low = models.PositiveIntegerField(default=1_500_000)
    bytes_high = models.PositiveIntegerField(default=3_000_000)
    texture_low = models.PositiveSmallIntegerField(default=1024)
    texture_high = models.PositiveSmallIntegerField(default=2048)
    dimension_tolerance_pct = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("3.0"))
    floating_part_pct = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("1.0"))
    max_jobs_per_product_per_day = models.PositiveSmallIntegerField(default=3)
    auto_select_enabled = models.BooleanField(default=False)  # nightly candidate selection (F6 step 1)
    auto_select_batch = models.PositiveSmallIntegerField(default=50)
    # 2D try-on (P9): the product's own photo with the background removed. Its checks are automatic; when they pass
    # it can go live without a reviewer (founder 2026-10-03: no manual work for every product).
    auto_publish_sprites = models.BooleanField(default=True)
    sprite_min_px = models.PositiveSmallIntegerField(default=200)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="asset_settings_singleton")]

    def __str__(self):
        return "Asset settings"


class KindProfile(BaseModel):
    """How a category kind becomes a try-on asset: mode, which dimension sets the scale, anchor, occluder."""

    kind = models.CharField(max_length=10, unique=True)  # catalog CategoryKind
    enabled = models.BooleanField(default=True)
    tryon_mode = models.CharField(max_length=16)  # catalog TryOnMode: LIVE_3D or VIEWER_360
    scale_dimension = models.CharField(max_length=17, blank=True)  # catalog DimensionKey; blank = default size
    scale_axis = models.CharField(max_length=1, choices=ScaleAxis.choices, default=ScaleAxis.X)
    default_size_mm = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    anchor = models.CharField(max_length=13, choices=Anchor.choices, default=Anchor.NONE)
    occluder = models.CharField(max_length=7, choices=Occluder.choices, default=Occluder.NONE)
    use_temple_template = models.BooleanField(default=False)  # glasses: template temples sized by TEMPLE_MM
    live_enabled = models.BooleanField(default=True)  # P9-T06: live try-on on/off for this kind, independently
    default_offset_mm = models.JSONField(default=list, blank=True)  # P9-T05: starting calibration for new versions
    default_rotation_deg = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ["kind"]

    def __str__(self):
        return self.kind


class GpuServiceConfig(models.Model):
    """Singleton (pk=1): our own GPU server (ADR-015, OQ-4 self-hosted). The secret is write-only (ADR-031)."""

    enabled = models.BooleanField(default=False)
    base_url = models.URLField(max_length=300, blank=True)
    secret_encrypted = models.TextField(blank=True)  # HMAC key shared with gpu_service
    timeout_bg_seconds = models.PositiveSmallIntegerField(default=120)
    timeout_3d_seconds = models.PositiveSmallIntegerField(default=900)
    timeout_vton_seconds = models.PositiveSmallIntegerField(default=180)
    cost_per_gpu_second = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0"))
    cost_currency = models.CharField(max_length=3, default="USD")
    last_check_at = models.DateTimeField(null=True, blank=True)
    last_check_ok = models.BooleanField(null=True, blank=True)
    last_check_detail = models.CharField(max_length=300, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="gpu_service_singleton")]

    def __str__(self):
        return self.base_url or "GPU service"

    @property
    def has_secret(self) -> bool:
        return bool(self.secret_encrypted)


class ModelRegistryEntry(BaseModel):
    """Licence registry (ADR-013): a model runs only when registered, commercial use allowed, active, not retired."""

    purpose = models.CharField(max_length=11, choices=ModelPurpose.choices)
    name = models.CharField(max_length=80)
    version = models.CharField(max_length=40)
    checksum = models.CharField(max_length=128, blank=True)  # what gpu_service reports for the loaded weights
    source_url = models.URLField(max_length=300, blank=True)
    code_licence = models.CharField(max_length=60)
    weights_licence = models.CharField(max_length=60)
    territory_notes = models.TextField(blank=True)
    commercial_allowed = models.BooleanField(default=False)
    is_active = models.BooleanField(default=False)  # the one used for its purpose
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")  # fmt: skip
    reviewed_at = models.DateTimeField(null=True, blank=True)
    retire_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["purpose", "name", "-version"]
        constraints = [
            models.UniqueConstraint(fields=["name", "version"], name="model_registry_unique"),
            models.UniqueConstraint(fields=["purpose"], condition=Q(is_active=True), name="model_registry_one_active"),
        ]

    def __str__(self):
        return f"{self.name}@{self.version}"


class TryOnAsset(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "ast"

    product = models.OneToOneField("catalog.Product", on_delete=models.CASCADE, related_name="tryon_asset")
    kind = models.CharField(max_length=10)
    mode = models.CharField(max_length=16)
    status = models.CharField(max_length=10, choices=AssetStatus.choices, default=AssetStatus.MISSING)
    active_version = models.ForeignKey("AssetVersion", null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")  # fmt: skip

    def __str__(self):
        return self.public_id


class AssetVersion(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "asv"

    asset = models.ForeignKey(TryOnAsset, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    origin = models.CharField(max_length=13, choices=Origin.choices)
    format = models.CharField(max_length=6, choices=AssetFormat.choices, default=AssetFormat.GLB)
    state = models.CharField(max_length=14, choices=VersionState.choices, default=VersionState.DRAFT)
    source_glb_key = models.CharField(max_length=300, blank=True)
    glb_high_key = models.CharField(max_length=300, blank=True)
    glb_low_key = models.CharField(max_length=300, blank=True)
    public_high_key = models.CharField(max_length=300, blank=True)  # set on publish (public-assets)
    public_low_key = models.CharField(max_length=300, blank=True)
    sprite_key = models.CharField(max_length=300, blank=True)  # SPRITE: trimmed transparent PNG (raw bucket)
    public_sprite_key = models.CharField(max_length=300, blank=True)
    bytes_high = models.PositiveIntegerField(default=0)
    bytes_low = models.PositiveIntegerField(default=0)
    triangles_high = models.PositiveIntegerField(default=0)
    triangles_low = models.PositiveIntegerField(default=0)
    dimensions_mm = models.JSONField(default=dict, blank=True)
    calibration = models.JSONField(default=dict, blank=True)
    validation_report = models.JSONField(default=dict, blank=True)
    generator = models.JSONField(default=dict, blank=True)
    thumbnails = models.JSONField(default=dict, blank=True)  # {front, side, top}: object keys
    gpu_seconds = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    reject_reason = models.CharField(max_length=300, blank=True)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["asset", "-version"]
        constraints = [models.UniqueConstraint(fields=["asset", "version"], name="asset_version_unique")]
        permissions = [
            ("review_assetversion", "Can approve, reject or send an asset version to an artist"),
            ("publish_assetversion", "Can publish or roll back asset versions"),
        ]

    def __str__(self):
        return self.public_id


class MaterialVariant(BaseModel):
    """ADR-018: one GLB, colour per product variant as material overrides."""

    asset_version = models.ForeignKey(AssetVersion, on_delete=models.CASCADE, related_name="materials")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.CASCADE, related_name="+")
    overrides = models.JSONField(default=dict)  # {"<material>": {"base_color": "#RRGGBB", "metalness", "roughness"}}

    class Meta:
        constraints = [models.UniqueConstraint(fields=["asset_version", "variant"], name="material_variant_unique")]


class AssetGenerationJob(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "agj"

    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    input_media = models.ForeignKey("catalog.ProductMedia", null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")  # fmt: skip
    status = models.CharField(max_length=10, choices=JobStatus.choices, default=JobStatus.QUEUED)
    error_code = models.CharField(max_length=17, choices=JobError.choices, blank=True)
    error_detail = models.CharField(max_length=300, blank=True)
    attempts = models.PositiveSmallIntegerField(default=1)
    idempotency_key = models.CharField(max_length=140, unique=True)
    gpu_seconds = models.DecimalField(max_digits=9, decimal_places=2, null=True, blank=True)
    cost_estimate = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    cost_currency = models.CharField(max_length=3, blank=True)
    result_version = models.ForeignKey(AssetVersion, null=True, blank=True, on_delete=models.SET_NULL,
                                       related_name="+")  # fmt: skip
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")  # fmt: skip
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        permissions = [("generate_asset", "Can request 3D generation")]


class QAReview(BaseModel, ImmutableModel):
    asset_version = models.ForeignKey(AssetVersion, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decision = models.CharField(max_length=14, choices=ReviewDecision.choices)
    checklist = models.JSONField(default=dict)
    notes = models.TextField(blank=True)
    seconds_spent = models.PositiveIntegerField(null=True, blank=True)  # exit gate: average review < 5 min
