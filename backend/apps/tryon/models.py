"""docs/04 §7-8: live try-on runs in the browser (ADR-012): for it the server keeps sessions, settings and QA records
only — no image, video or landmark. Photo try-on (Phase 8, ADR-014) keeps the shopper's photo and results only in
private buckets with expiry; rows here hold keys and metadata, never pixels."""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Q

from apps.core.enums import SubjectType
from apps.core.models import BaseModel, PublicIdMixin

from .enums import (
    AiProviderKind,
    AlignmentReason,
    DeviceClass,
    FailureReason,
    GarmentTextureStatus,
    JobError,
    JobStatus,
    PhotoViews,
    RejectReason,
    ResultAction,
    SessionStatus,
    Tier,
    UploadStatus,
)


def default_anchor_points() -> dict:
    """Where each product sits in the MediaPipe canonical face model (millimetres; +Y up, +Z out of the face).
    NOSE_BRIDGE is the front of the glasses frame: about 5 mm in front of the skin at the bridge (z 52.4) — lenses
    sit about 12 mm in front of the eyes, as real glasses do — at eye height."""
    return {
        "NOSE_BRIDGE": [0.0, 29.0, 57.0],
        "EARLOBE_LEFT": [-78.0, -18.0, -35.0],
        "EARLOBE_RIGHT": [78.0, -18.0, -35.0],
        "NECK_BASE": [0.0, -150.0, -10.0],
    }


def default_head_size() -> list:
    return [150.0, 220.0, 170.0]  # width, height, depth of the back-of-head part of HEAD_V1 (the face is its own mesh)


def default_head_centre() -> list:
    return [0.0, 10.0, -45.0]  # far enough back that it never reaches in front of the face


def default_wrist_size() -> list:
    return [62.0, 45.0]  # width, thickness of the HAND_V1 occluder at the wrist


def default_gemini_prompt() -> str:
    return (
        "The first image is a person, the second image is a {garment_type}. Make the same person wear exactly this "
        "garment: keep its colour, print, embroidery, length and cut. Keep the person's face, skin, hair, body "
        "shape, pose and the background unchanged. Photorealistic, natural fabric drape and folds, correct "
        "lighting. Return one image only."
    )


def default_back_prompt() -> str:
    return (
        "The first image is a person seen from the front, the second image shows the BACK of a {garment_type}. "
        "Show the same person seen from behind, wearing exactly this garment: keep the colour, print, embroidery, "
        "length and cut shown in the second image. Keep the person's hair, skin, body shape, height and the "
        "background. Photorealistic, natural fabric drape and folds, correct lighting. Return one image only."
    )


def default_back_guess_prompt() -> str:
    return (
        "The first image is a person seen from the front, the second image shows the FRONT of a {garment_type}. "
        "Show the same person seen from behind, wearing this garment. Keep its colour, fabric, length and cut. Do "
        "not copy prints, logos or embroidery from the front onto the back unless they clearly wrap around; a plain "
        "back is most likely. Keep the person's hair, skin, body shape, height and the background. Photorealistic, "
        "natural fabric drape and folds, correct lighting. Return one image only."
    )


def default_garment_fit() -> dict:
    return {
        "width": 1.05,
        "length": 1.10,
        "neck": 0.20,
        "opacity": 1.0,
        "tolerance": 40,
        "visibility": 0.50,
        "layer_max_px": 900,
    }


def default_garment3d() -> dict:
    """ADR-038 calibration of the live 3D garment engine (console → Live try-on settings)."""
    return {
        "fov_deg": 55.0,  # camera field of view assumed for phones/laptops
        "shoulder_reference": 0.34,  # MediaPipe shoulder distance (m) of the person the template's size fits
        "torso_reference": 0.55,  # shoulder-centre → hip-centre distance (m) for the template's length
        "min_visibility": 0.6,  # torso landmarks below this hide the garment
        "arm_visibility": 0.5,  # arm landmarks below this keep the sleeve at rest
        "hold_ms": 1200,  # keep the last pose this long when tracking drops
        "exposure": 0.95,
        "environment": 0.45,
        "key_light": 0.9,
        "ambient": 0.25,
    }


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
    # The standard face shape is pushed back by this much so it only hides what is clearly behind a real face.
    face_inset_mm = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("8.0"))
    # Glass-like lenses (KHR_materials_transmission) become a see-through tint over the camera picture: darkest
    # tint for dark lenses (clear lenses get proportionally less), and how strongly they reflect the room light.
    lens_opacity = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.70"))
    lens_reflection = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.10"))
    finger_width_mm = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("18.0"))
    # P9-T03: an earring on the ear turned away from the camera is hidden beyond this head turn (degrees).
    earring_hide_yaw_deg = models.DecimalField(max_digits=4, decimal_places=1, default=Decimal("30.0"))
    abandon_minutes = models.PositiveSmallIntegerField(default=30)
    # Guidance (docs/08 §5): face width as a share of the picture, allowed off-centre share, minimum light 0..1.
    guide_min_face_share = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.12"))
    guide_max_face_share = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.75"))
    guide_centre_tolerance = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.30"))
    guide_min_light = models.DecimalField(max_digits=3, decimal_places=2, default=Decimal("0.15"))
    garment_fit = models.JSONField(default=default_garment_fit)
    # ADR-038 live 3D garments: off until the founder switches it on; one rigged template (public storage key).
    garment3d_enabled = models.BooleanField(default=False)
    garment_template_key = models.CharField(max_length=300, blank=True)
    garment3d = models.JSONField(default=default_garment3d)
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


# --- Photo try-on (Phase 8, docs/04 §8). Pictures live only in private buckets; staff never see them.


class VtonUpload(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "upl"

    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    object_key = models.CharField(max_length=300)  # private-uploads
    content_type = models.CharField(max_length=20)
    bytes = models.PositiveIntegerField()
    sha256 = models.CharField(max_length=64, blank=True)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)
    consent = models.ForeignKey("accounts.ConsentRecord", on_delete=models.PROTECT, related_name="+")
    reuse_allowed = models.BooleanField(default=False)  # PHOTO_REUSE consent: kept for the reuse window
    status = models.CharField(max_length=14, choices=UploadStatus.choices, default=UploadStatus.PENDING_UPLOAD)
    reject_reason = models.CharField(max_length=15, choices=RejectReason.choices, blank=True)
    expires_at = models.DateTimeField()
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["subject_type", "subject_id"]), models.Index(fields=["status", "expires_at"])]

    def __str__(self):
        return self.public_id


class TryOnJob(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "job"

    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    upload = models.ForeignKey(VtonUpload, on_delete=models.CASCADE, related_name="jobs")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.CASCADE, related_name="+")
    garment_media = models.ForeignKey("catalog.ProductMedia", null=True, on_delete=models.SET_NULL, related_name="+")
    garment_type = models.CharField(max_length=10)
    status = models.CharField(max_length=14, choices=JobStatus.choices, default=JobStatus.QUEUED)
    progress = models.SmallIntegerField(default=0)
    priority = models.SmallIntegerField(default=0)  # 0 normal, 10 priority plan
    provider = models.CharField(max_length=40, blank=True)
    model_version = models.CharField(max_length=120, blank=True)
    attempts = models.SmallIntegerField(default=0)
    error_code = models.CharField(max_length=20, choices=JobError.choices, blank=True)
    idempotency_key = models.CharField(max_length=160, unique=True)
    reservation_id = models.CharField(max_length=40, blank=True)
    queued_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    finished_at = models.DateTimeField(null=True, blank=True)
    gpu_seconds = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True)
    cost_estimate_amount = models.DecimalField(max_digits=10, decimal_places=4, null=True, blank=True)
    cost_estimate_currency = models.CharField(max_length=3, blank=True)

    class Meta:
        indexes = [models.Index(fields=["status", "priority", "queued_at"]),
                   models.Index(fields=["subject_type", "subject_id"])]  # fmt: skip

    def __str__(self):
        return self.public_id


class TryOnResult(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "res"

    job = models.OneToOneField(TryOnJob, on_delete=models.CASCADE, related_name="result")
    upload = models.ForeignKey(VtonUpload, on_delete=models.CASCADE, related_name="results")
    variant = models.ForeignKey("catalog.Variant", on_delete=models.CASCADE, related_name="+")
    object_key = models.CharField(max_length=300)  # private-results
    extra_keys = models.JSONField(default=list, blank=True)  # ADR-040: [the back picture] when one was made
    width = models.PositiveIntegerField()
    height = models.PositiveIntegerField()
    quality_score = models.SmallIntegerField(null=True, blank=True)
    safety_flags = models.JSONField(default=dict, blank=True)
    expires_at = models.DateTimeField()
    deleted_at = models.DateTimeField(null=True, blank=True)
    user_action = models.CharField(max_length=7, choices=ResultAction.choices, default=ResultAction.NONE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["upload", "variant"], condition=models.Q(deleted_at=None),
                                               name="result_upload_variant_live")]  # fmt: skip  # colour-switch cache

    def __str__(self):
        return self.public_id


def _d(value: str):
    return models.DecimalField(max_digits=5, decimal_places=2, default=Decimal(value))


PHOTO_PROVIDERS = [("GPU_SERVICE", "GPU server"), ("GEMINI", "Google Gemini"), *AiProviderKind.choices]


class VtonSettings(models.Model):
    """Singleton (pk=1): photo try-on limits, retention, capture guidance and admission control, edited in the
    console → Advanced → Photo try-on settings. Defaults are the docs' values (docs/05 §2.7, 08 §5.2, 10 §5)."""

    max_upload_mb = models.PositiveSmallIntegerField(default=10)
    min_side_px = models.PositiveSmallIntegerField(default=512)
    max_pixels = models.PositiveIntegerField(default=40_000_000)  # decompression-bomb guard
    upload_ttl_hours = models.PositiveSmallIntegerField(default=24)
    reuse_ttl_days = models.PositiveSmallIntegerField(default=30)  # with PHOTO_REUSE consent
    result_ttl_days = models.PositiveSmallIntegerField(default=30)
    max_attempts = models.PositiveSmallIntegerField(default=3)
    queue_wait_limit_seconds = models.PositiveSmallIntegerField(default=60)  # admission control
    expected_gpu_seconds = models.DecimalField(max_digits=6, decimal_places=2, default=Decimal("10"))
    daily_gpu_spend_cap = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))  # 0 = no cap
    gpu_price_per_second = models.DecimalField(max_digits=10, decimal_places=6, default=Decimal("0.000200"))
    cost_currency = models.CharField(max_length=3, default="USD")
    guide_min_height = _d("0.60")
    guide_max_height = _d("0.90")
    guide_level = _d("0.05")
    guide_arms = _d("0.08")
    guide_visibility = _d("0.60")
    guide_hold_seconds = _d("1.50")
    # Tops (garment type TOP): only head to hips must be in view, so a laptop camera works from about a metre away.
    guide_upper_min_height = _d("0.40")  # nose to hips, share of the frame height
    guide_upper_max_height = _d("0.85")
    countdown_seconds = models.PositiveSmallIntegerField(default=3)
    capture_max_px = models.PositiveSmallIntegerField(default=1920)
    capture_quality = _d("0.90")
    # Who makes the picture: our gpu_service, or Google Gemini ("Nano Banana") with a write-only key (ADR-031).
    provider = models.CharField(max_length=20, choices=PHOTO_PROVIDERS, default="GPU_SERVICE")
    gemini_api_key_encrypted = models.TextField(blank=True)
    gemini_model = models.CharField(max_length=80, default="gemini-3.1-flash-image")
    gemini_prompt = models.TextField(default=default_gemini_prompt)
    gemini_timeout_seconds = models.PositiveSmallIntegerField(default=120)
    gemini_cost_per_image = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0.0400"))
    # ADR-040: front only, or front and back (one usage); the back uses the brand's back photo when it has one,
    # else the AI shows the back from the front photo. Test mode: free staff-only pictures, no AI service called.
    views = models.CharField(max_length=10, choices=PhotoViews.choices, default=PhotoViews.FRONT)
    back_prompt = models.TextField(default=default_back_prompt)
    back_guess_prompt = models.TextField(default=default_back_guess_prompt)
    test_mode = models.BooleanField(default=False)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "photo try-on settings"

    @property
    def has_gemini_key(self) -> bool:
        return bool(self.gemini_api_key_encrypted)


class GarmentTexture(PublicIdMixin, BaseModel):
    """ADR-038: the texture atlas that dresses the rigged garment template as one product (or one colour of it)."""

    PUBLIC_ID_PREFIX = "gtx"

    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="garment_textures")
    variant = models.ForeignKey("catalog.Variant", null=True, blank=True, on_delete=models.CASCADE,
                                related_name="garment_textures")  # fmt: skip
    image_key = models.CharField(max_length=300)  # public-assets bucket (CDN)
    status = models.CharField(max_length=10, choices=GarmentTextureStatus.choices, default=GarmentTextureStatus.DRAFT)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                    related_name="+")  # fmt: skip

    class Meta:
        indexes = [models.Index(fields=["product", "status"], name="tryon_gtx_product_status")]

    def __str__(self):
        return self.public_id


class AiProvider(models.Model):
    """One external photo try-on API (OpenAI, FLUX VTO, FASHN): write-only encrypted key, model id, prompt, timeout
    and a few provider options, edited in the console → System settings → AI providers (ADR-031/ADR-039)."""

    kind = models.CharField(max_length=20, choices=AiProviderKind.choices, unique=True)
    api_key_encrypted = models.TextField(blank=True)
    model = models.CharField(max_length=80)
    prompt = models.TextField(blank=True)
    timeout_seconds = models.PositiveSmallIntegerField(default=180)
    cost_per_image = models.DecimalField(max_digits=8, decimal_places=4, default=Decimal("0"))  # ADR-040 budget
    options = models.JSONField(default=dict, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return self.kind

    @property
    def has_key(self) -> bool:
        return bool(self.api_key_encrypted)
