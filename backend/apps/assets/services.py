"""AI 3D Asset Factory (ADR-013, docs/07 F6): request → bg removal → image-to-3D on our gpu_service → scale →
category template → validate → optimise (LOD) → thumbnails → human review → publish. Every limit, rule and
switch is console data; models run only when registered with a commercial licence."""

import hashlib
import re
from datetime import timedelta
from decimal import Decimal
from typing import Any

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from apps.catalog import selectors as catalog_selectors
from apps.catalog import services as catalog_services
from apps.core import crypto, storage
from apps.core.exceptions import DomainError, RetryableError
from apps.core.services import record_audit
from apps.core.state import StateMachine
from apps.ingestion import services as ingestion_services
from apps.ingestion.media import MediaError
from apps.tryon.providers.base import InferenceError, InferenceProvider, InferenceResult, StorageRef
from apps.tryon.providers.fake import FakeInferenceProvider
from apps.tryon.providers.gpu_service import GpuServiceProvider

from . import geometry
from .enums import (
    CHECKLIST,
    Anchor,
    AssetFormat,
    AssetStatus,
    JobError,
    JobStatus,
    ModelPurpose,
    Origin,
    ReviewDecision,
    VersionState,
)
from .models import (
    AssetGenerationJob,
    AssetSettings,
    AssetVersion,
    GpuServiceConfig,
    KindProfile,
    MaterialVariant,
    ModelRegistryEntry,
    QAReview,
    TryOnAsset,
)
from .profiles import DEFAULT_PROFILES

RAW = "ingestion-raw"  # drafts, cut-outs and thumbnails (private)
PUBLIC = "public-assets"  # published GLBs (CDN)
V = VersionState
VERSION_STATES = StateMachine(
    {
        V.DRAFT: {V.AUTO_VALIDATED, V.REJECTED},
        V.AUTO_VALIDATED: {V.HUMAN_APPROVED, V.REJECTED},
        V.HUMAN_APPROVED: {V.PUBLISHED, V.REJECTED},
        V.PUBLISHED: {V.RETIRED},
        V.RETIRED: {V.PUBLISHED},
    },
    field="state",
    action_prefix="asset_version",
)
HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action: str, target, actor, *, before=None, after=None, request=None) -> None:
    record_audit(action=action, target_type=target._meta.label_lower,
                 target_public_id=getattr(target, "public_id", str(target.pk)), actor=actor, before=before,
                 after=after, request=request)  # fmt: skip


# --- Settings, kind profiles, GPU service, model registry (console, ADR-031)


def settings_row() -> AssetSettings:
    return AssetSettings.objects.get_or_create(pk=1)[0]


def seed() -> None:
    settings_row()
    GpuServiceConfig.objects.get_or_create(pk=1)
    for kind, (mode, dimension, axis, default, anchor, occluder, temples) in DEFAULT_PROFILES.items():
        KindProfile.objects.get_or_create(kind=kind, defaults={
            "tryon_mode": mode, "scale_dimension": dimension, "scale_axis": axis,
            "default_size_mm": Decimal(default) if default else None, "anchor": anchor, "occluder": occluder,
            "use_temple_template": temples,
        })  # fmt: skip


INT_LIMITS = {
    "triangles_low": (1_000, 500_000),
    "triangles_high": (1_000, 2_000_000),
    "bytes_low": (50_000, 50_000_000),
    "bytes_high": (50_000, 100_000_000),
    "texture_low": (128, 8192),
    "texture_high": (128, 8192),
    "max_jobs_per_product_per_day": (1, 50),
    "auto_select_batch": (1, 1000),
    "sprite_min_px": (32, 4096),
}


def save_settings(*, values: dict, actor, request=None) -> AssetSettings:
    row = settings_row()
    before = {name: str(getattr(row, name)) for name in values}
    for name, (low, high) in INT_LIMITS.items():
        if name in values and not low <= int(values[name]) <= high:
            raise _invalid(name)
    for name in ("dimension_tolerance_pct", "floating_part_pct"):
        if name in values and not Decimal("0") <= Decimal(str(values[name])) <= Decimal("50"):
            raise _invalid(name)
    if int(values.get("triangles_low", row.triangles_low)) > int(values.get("triangles_high", row.triangles_high)):
        raise _invalid("triangles_low", "low_above_high")
    for name, value in values.items():
        setattr(row, name, value)
    row.updated_by = actor
    row.save()
    _audit("assets.settings_updated", row, actor, before=before, after={k: str(v) for k, v in values.items()},
           request=request)  # fmt: skip
    return row


def save_profile(*, profile: KindProfile, values: dict, actor, request=None) -> KindProfile:
    if values.get("tryon_mode") not in ("LIVE_2D", "LIVE_3D", "VIEWER_360"):
        raise _invalid("tryon_mode")
    for name, limit in (("default_offset_mm", 100), ("default_rotation_deg", 360)):
        vector = values.get(name)
        if vector and (len(vector) != 3 or any(abs(float(v)) > limit for v in vector)):
            raise _invalid(name)
    if values.get("scale_dimension") and values["scale_dimension"] not in catalog_selectors.dimension_keys():
        raise _invalid("scale_dimension")
    size = values.get("default_size_mm")
    if size is not None and not Decimal("1") <= Decimal(str(size)) <= Decimal("2000"):
        raise _invalid("default_size_mm")
    if not values.get("scale_dimension") and size is None:
        raise _invalid("default_size_mm", "size_or_dimension_required")
    if values.get("tryon_mode") in ("LIVE_2D", "LIVE_3D") and values.get("anchor") == Anchor.NONE:
        raise _invalid("anchor", "anchor_required_for_live")
    before = {name: str(getattr(profile, name)) for name in values}
    for name, value in values.items():
        setattr(profile, name, value)
    profile.save()
    _audit("assets.profile_updated", profile, actor, before=before, after={k: str(v) for k, v in values.items()},
           request=request)  # fmt: skip
    return profile


def save_gpu_config(*, enabled: bool, base_url: str, secret: str, timeouts: dict[str, int],
                    cost_per_gpu_second, cost_currency: str, actor, request=None) -> GpuServiceConfig:  # fmt: skip
    config = GpuServiceConfig.objects.get_or_create(pk=1)[0]
    base_url = base_url.strip()
    if base_url and not base_url.startswith(("https://", "http://")):
        raise _invalid("base_url")
    if secret.strip() and len(secret.strip()) < 32:
        raise _invalid("secret", "secret_too_short")
    for name, value in timeouts.items():
        if not 5 <= int(value) <= 3600:
            raise _invalid(name)
    if Decimal(str(cost_per_gpu_second)) < 0:
        raise _invalid("cost_per_gpu_second")
    if secret.strip():
        config.secret_encrypted = crypto.encrypt(secret.strip())
    if enabled and not (base_url and config.secret_encrypted):
        raise _invalid("enabled", "incomplete_credentials")
    before = {"enabled": config.enabled, "base_url": config.base_url}
    config.enabled, config.base_url = enabled, base_url
    config.timeout_bg_seconds = int(timeouts.get("timeout_bg_seconds", config.timeout_bg_seconds))
    config.timeout_3d_seconds = int(timeouts.get("timeout_3d_seconds", config.timeout_3d_seconds))
    config.timeout_vton_seconds = int(timeouts.get("timeout_vton_seconds", config.timeout_vton_seconds))
    config.cost_per_gpu_second, config.cost_currency = Decimal(str(cost_per_gpu_second)), cost_currency.upper()
    config.updated_by = actor
    config.save()
    _audit("assets.gpu_service_updated", config, actor, before=before,
           after={"enabled": enabled, "base_url": base_url, "secret_changed": bool(secret.strip())},
           request=request)  # fmt: skip
    return config


def provider() -> InferenceProvider:
    """Our gpu_service when switched on; the fake only where settings allow it (tests, local without GPU)."""
    config = GpuServiceConfig.objects.get_or_create(pk=1)[0]
    if config.enabled:
        return GpuServiceProvider(
            base_url=config.base_url, secret=crypto.decrypt(config.secret_encrypted),
            timeouts={"bg": config.timeout_bg_seconds, "3d": config.timeout_3d_seconds,
                      "vton": config.timeout_vton_seconds},
        )  # fmt: skip
    if getattr(settings, "INFERENCE_FAKE_PROVIDER", False):
        return FakeInferenceProvider()
    raise InferenceError("PROVIDER_DOWN", "gpu service is switched off")


def check_gpu(*, actor, request=None) -> dict:
    """Console "Test connection": /healthz, and which reported models are registered for commercial use."""
    config = GpuServiceConfig.objects.get_or_create(pk=1)[0]
    try:
        health = provider().health()
        models = health.get("models", [])
        unregistered = [m for m in models if licence_block(m.get("purpose", ""), m.get("name", ""),
                                                           m.get("version", ""), m.get("checksum", ""))]  # fmt: skip
        ok, detail = bool(health.get("ok")), f"{len(models)} model(s), {len(unregistered)} not cleared"
    except InferenceError as error:
        ok, detail, models = False, error.code + (f": {error.detail}" if error.detail else ""), []
    config.last_check_at, config.last_check_ok, config.last_check_detail = timezone.now(), ok, detail[:300]
    config.save(update_fields=["last_check_at", "last_check_ok", "last_check_detail"])
    _audit("assets.gpu_service_checked", config, actor, after={"ok": ok}, request=request)
    return {"ok": ok, "detail": detail, "models": models}


def save_model_entry(*, entry: ModelRegistryEntry | None, values: dict, actor, request=None) -> ModelRegistryEntry:
    for name in ("name", "version", "code_licence", "weights_licence"):
        if not str(values.get(name, "")).strip():
            raise _invalid(name, "required")
    if values.get("purpose") not in ModelPurpose.values:
        raise _invalid("purpose")
    entry = entry or ModelRegistryEntry()
    before = {"commercial_allowed": entry.commercial_allowed, "is_active": entry.is_active} if entry.pk else None
    with transaction.atomic():
        if values.get("is_active"):
            ModelRegistryEntry.objects.filter(purpose=values["purpose"], is_active=True).exclude(pk=entry.pk).update(
                is_active=False
            )
        for name, value in values.items():
            setattr(entry, name, value.strip() if isinstance(value, str) else value)
        entry.reviewed_by, entry.reviewed_at = actor, timezone.now()
        entry.save()
    _audit("assets.model_registry_saved", entry, actor, before=before,
           after={"name": entry.name, "version": entry.version, "commercial_allowed": entry.commercial_allowed,
                  "is_active": entry.is_active}, request=request)  # fmt: skip
    return entry


def active_model(purpose: str) -> ModelRegistryEntry | None:
    entry = ModelRegistryEntry.objects.filter(purpose=purpose, is_active=True).first()
    now = timezone.now()
    if entry is None or not entry.commercial_allowed or (entry.retire_at and entry.retire_at <= now):
        return None
    return entry


def licence_block(purpose: str, name: str, version: str, checksum: str) -> str:
    """'' when the model may run; otherwise why not (ModelRegistry rule, ADR-013)."""
    entry = active_model(purpose)
    if entry is None:
        return "no_active_commercial_model"
    if (entry.name, entry.version) != (name, version):
        return "model_mismatch"
    if entry.checksum and checksum and entry.checksum != checksum:
        return "checksum_mismatch"
    return ""


# --- Candidates and generation requests (F6 steps 1–2)


def profile_for(product) -> KindProfile | None:
    return KindProfile.objects.filter(kind=product.category.kind, enabled=True).first()


def candidate_media(product):
    """The best CLEAN_PRODUCT image with display rights (primary first)."""
    rows = product.media.filter(image_class="CLEAN_PRODUCT", rights_status="APPROVED")
    primary = rows.filter(pk=product.primary_media_id).first() if product.primary_media_id else None
    return primary or rows.order_by("sort_order", "id").first()


def required_size_mm(product, profile: KindProfile) -> float | None:
    if profile.scale_dimension:
        value = product.dimensions.filter(key=profile.scale_dimension).values_list("value_mm", flat=True).first()
        if value:
            return float(value)
    return float(profile.default_size_mm) if profile.default_size_mm else None


def _asset_for(product, profile: KindProfile) -> TryOnAsset:
    defaults = {"kind": profile.kind, "mode": profile.tryon_mode}
    asset, _ = TryOnAsset.objects.get_or_create(product=product, defaults=defaults)
    return asset


def _fail(job: AssetGenerationJob, code: str, detail: str = "") -> AssetGenerationJob:
    job.status, job.error_code, job.error_detail = JobStatus.FAILED, code, detail[:300]
    job.finished_at = timezone.now()
    job.save(update_fields=["status", "error_code", "error_detail", "finished_at", "updated_at"])
    if hasattr(job.product, "tryon_asset"):
        recompute_status(job.product.tryon_asset)
    return job


def request_generation(*, product, media=None, actor=None, retry_of: AssetGenerationJob | None = None,
                       request=None) -> AssetGenerationJob:  # fmt: skip
    """F6: one job per product + image (idempotent). Refusals that need no GPU end as FAILED jobs at once."""
    profile = profile_for(product)
    if profile is None:
        raise DomainError("UNSUPPORTED_PRODUCT", details={"kind": product.category.kind})
    if not ingestion_services.transform_allowed(product):
        raise DomainError("PERMISSION_DENIED", fields={"product": ["media_transform_not_allowed"]})
    media = media or candidate_media(product)
    attempt = (retry_of.attempts + 1) if retry_of else 1
    key = f"{product.public_id}:{media.sha256 if media else 'none'}:{attempt}"
    if existing := AssetGenerationJob.objects.filter(idempotency_key=key).first():
        return existing
    since = timezone.now() - timedelta(days=1)
    if AssetGenerationJob.objects.filter(product=product, created_at__gte=since).count() >= (
        settings_row().max_jobs_per_product_per_day
    ):
        raise DomainError("RATE_LIMITED", details={"product": product.public_id})
    asset = _asset_for(product, profile)
    job = AssetGenerationJob.objects.create(product=product, input_media=media, idempotency_key=key,
                                            attempts=attempt, requested_by=actor)  # fmt: skip
    _audit("assets.generation_requested", job, actor, after={"product": product.public_id}, request=request)
    if media is None:
        return _fail(job, JobError.NO_CLEAN_IMAGE)
    if required_size_mm(product, profile) is None:
        return _fail(job, JobError.NO_DIMENSIONS)
    purposes = [ModelPurpose.BG_REMOVAL]
    if profile.tryon_mode != "LIVE_2D":
        purposes.append(ModelPurpose.IMAGE_TO_3D)
    for purpose in purposes:
        if active_model(purpose) is None:
            return _fail(job, JobError.LICENCE_BLOCKED, f"{purpose}: no registered commercial model")
    recompute_status(asset, running=True)
    from .tasks import run_generation

    transaction.on_commit(lambda: run_generation.delay(job.pk))
    return job


def bulk_generate(*, brand=None, category=None, actor, limit: int = 500, request=None) -> dict:
    """Console: queue generation for every eligible product of a brand and/or category (founder 2026-10-02)."""
    rows = catalog_selectors.asset_candidates(brand=brand, category=category, kinds=enabled_kinds())
    rows = rows.exclude(tryon_asset__status__in=[AssetStatus.LIVE, AssetStatus.GENERATING, AssetStatus.IN_REVIEW])
    counts: dict[str, int] = {}
    for product in rows[:limit]:
        try:
            job = request_generation(product=product, actor=actor, request=request)
            outcome = job.error_code or "queued"
        except DomainError as error:
            outcome = (list(error.fields.values())[0][0] if error.fields else error.code).lower()
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


def prepare_product(*, product, actor=None, request=None) -> tuple[str, AssetGenerationJob | None]:
    """F3 preparation entry point: resolve the database kind profile and queue one idempotent asset job."""
    profile = profile_for(product)
    if profile is None:
        return "unsupported_kind", None
    asset = _asset_for(product, profile)
    if asset.active_version_id or asset.status in (AssetStatus.GENERATING, AssetStatus.LIVE):
        return "already_ready", None
    try:
        job = request_generation(product=product, actor=actor, request=request)
    except DomainError as error:
        return (list(error.fields.values())[0][0] if error.fields else error.code).lower(), None
    return (job.error_code or ("done" if job.status == JobStatus.DONE else "queued")).lower(), job


def prepare_catalog(*, brand=None, category=None, actor=None, limit: int = 500, request=None) -> dict:
    """F3 orchestration for published catalog rows; all mode, dimensions and limits come from KindProfile/Settings."""
    rows = catalog_selectors.asset_candidates(brand=brand, category=category, kinds=enabled_kinds())
    counts: dict[str, int] = {}
    for product in rows[:limit]:
        outcome, _job = prepare_product(product=product, actor=actor, request=request)
        counts[outcome] = counts.get(outcome, 0) + 1
    return counts


def enabled_kinds() -> list[str]:
    return list(KindProfile.objects.filter(enabled=True).values_list("kind", flat=True))


def auto_select() -> dict:
    """Nightly (if switched on in Assets → Settings): queue a batch of candidates without an asset."""
    row = settings_row()
    if not row.auto_select_enabled:
        return {}
    return prepare_catalog(actor=None, limit=row.auto_select_batch)


# --- The pipeline (F6 step 3–4), run by the `assets` queue


def _key(job_or_version, name: str, ext: str) -> str:
    return storage.object_key(RAW, f"{job_or_version.public_id}-{name}", ext)


def _put(purpose: str, key: str, data: bytes, content_type: str) -> None:
    storage.client().put_object(Bucket=storage.bucket_name(purpose), Key=key, Body=data, ContentType=content_type)


def _get(purpose: str, key: str) -> bytes:
    return storage.client().get_object(Bucket=storage.bucket_name(purpose), Key=key)["Body"].read()


def media_ref(media, name: str) -> StorageRef:
    """A product image as a storage object the GPU server can read: our stored copy, else a fresh SSRF-safe JPEG
    copy in ingestion-raw under `name` (asset factory input, photo try-on garment)."""
    if media.object_key:
        return StorageRef(PUBLIC, media.object_key, "image/jpeg")
    key = storage.object_key(RAW, name, "jpg")
    _put(RAW, key, ingestion_services.fetch_image_jpeg(media.source_url), "image/jpeg")
    return StorageRef(RAW, key, "image/jpeg")


def transform_allowed(product) -> bool:
    """ADR-011/013: may 3D or photo try-on derive from this product's images?"""
    return ingestion_services.transform_allowed(product)


def _input_ref(job: AssetGenerationJob) -> StorageRef:
    assert job.input_media is not None  # jobs without an image fail before the pipeline (NO_CLEAN_IMAGE)
    return media_ref(job.input_media, f"{job.public_id}-input")


def _step(job: AssetGenerationJob, status: str) -> None:
    job.status = status
    job.save(update_fields=["status", "updated_at"])


def _check_result(purpose: str, result: InferenceResult) -> None:
    if reason := licence_block(purpose, result.model, result.model_version, result.checksum):
        raise InferenceError("LICENCE_BLOCKED", f"{purpose}: {reason}")


def run_generation(job_pk: int) -> AssetGenerationJob:
    job = AssetGenerationJob.objects.select_related("product__category", "input_media").get(pk=job_pk)
    if job.status != JobStatus.QUEUED:
        return job
    product, gpu = job.product, provider()
    profile = profile_for(product)
    if profile is None:
        return _fail(job, JobError.GENERATION_FAILED, "kind switched off")
    job.started_at = timezone.now()
    seconds = 0.0
    stage_error = JobError.BG_REMOVAL_FAILED
    try:
        _step(job, JobStatus.BG_REMOVAL)
        source = _input_ref(job)
        cutout = StorageRef(RAW, _key(job, "cutout", "png"), "image/png")
        result = gpu.remove_background(source=source, output=cutout)
        _check_result(ModelPurpose.BG_REMOVAL, result)
        seconds += result.gpu_seconds
        if profile.tryon_mode == "LIVE_2D":  # P9: the cut-out photo is the asset; no 3D model, no GPU needed
            _step(job, JobStatus.SCALING)
            version = build_sprite_version(product=product, profile=profile, png=_get(RAW, cutout.key),
                                           generator={"model": result.model, "version": result.model_version},
                                           gpu_seconds=Decimal(str(round(seconds, 2))))  # fmt: skip
            return _finish(job, version, seconds)
        _step(job, JobStatus.GENERATING)
        stage_error = JobError.GENERATION_FAILED
        raw = StorageRef(RAW, _key(job, "raw", "glb"), "model/gltf-binary")
        result = gpu.image_to_3d(source=cutout, output=raw, seed=0)
        _check_result(ModelPurpose.IMAGE_TO_3D, result)
        seconds += result.gpu_seconds
        generator = {"model": result.model, "version": result.model_version, "checksum": result.checksum,
                     "licence": active_model(ModelPurpose.IMAGE_TO_3D).weights_licence, "seed": 0}  # type: ignore[union-attr]  # fmt: skip
        _step(job, JobStatus.SCALING)
        version = build_version(product=product, profile=profile, glb=_get(RAW, raw.key), origin=Origin.AI_GENERATED,
                                source_key=raw.key, generator=generator, rescale=True,
                                gpu_seconds=Decimal(str(round(seconds, 2))))  # fmt: skip
    except InferenceError as error:
        if error.code == "PROVIDER_DOWN":
            job.status = JobStatus.QUEUED  # the task retries with backoff
            job.save(update_fields=["status", "updated_at"])
            raise RetryableError(error.detail or error.code) from error
        code = {"TIMEOUT": JobError.TIMEOUT, "LICENCE_BLOCKED": JobError.LICENCE_BLOCKED}.get(error.code, stage_error)
        return _fail(job, code, error.detail)
    except MediaError as error:
        return _fail(job, JobError.NO_CLEAN_IMAGE, str(error))
    except geometry.GeometryError as error:
        return _fail(job, JobError.GENERATION_FAILED, str(error))
    return _finish(job, version, seconds)


def _finish(job: AssetGenerationJob, version: AssetVersion, seconds: float) -> AssetGenerationJob:
    config = GpuServiceConfig.objects.get_or_create(pk=1)[0]
    job.gpu_seconds = Decimal(str(round(seconds, 2)))
    job.cost_estimate = (job.gpu_seconds * config.cost_per_gpu_second).quantize(Decimal("0.0001"))
    job.cost_currency = config.cost_currency
    job.result_version = version
    if version.state == V.REJECTED:
        _fail(job, JobError.VALIDATION_FAILED, "see the version's validation report")
    else:
        job.status, job.finished_at = JobStatus.DONE, timezone.now()
    job.save()
    recompute_status(version.asset)
    return job


def build_sprite_version(*, product, profile: KindProfile, png: bytes, generator: dict,
                         gpu_seconds: Decimal | None = None,
                         origin: str = Origin.AI_GENERATED) -> AssetVersion:  # fmt: skip
    """P9 2D try-on: trim the cut-out, size it from the product's measurement, check it, keep it as a SPRITE
    version. When the checks pass and Assets settings allow it, it goes live at once (it is the product's own
    photo)."""
    limits = settings_row()
    size_mm = required_size_mm(product, profile)
    try:
        sprite = geometry.cutout(png, max_px=limits.texture_high)
    except geometry.GeometryError:
        sprite = None
    report = geometry.Report()
    report.add("opens", sprite is not None)
    if sprite is not None:
        smallest = min(sprite.width, sprite.height)
        report.add("transparency", 2.0 <= sprite.clear_share <= 95.0, sprite.clear_share, "2-95 %")
        report.add("resolution", smallest >= limits.sprite_min_px, smallest, limits.sprite_min_px)
        report.add("bytes_low", len(sprite.png) <= limits.bytes_low, len(sprite.png), limits.bytes_low)
    report.add("dimensions", size_mm is not None, size_mm, profile.scale_dimension or "default size")
    report.add("anchor", profile.anchor != "NONE", profile.anchor)
    width_mm = height_mm = 0.0
    if sprite is not None and size_mm:
        ratio = sprite.height / sprite.width
        width_mm, height_mm = (size_mm / ratio, size_mm) if profile.scale_axis == "Y" else (size_mm, size_mm * ratio)
    asset = _asset_for(product, profile)
    with transaction.atomic():
        last = asset.versions.order_by("-version").values_list("version", flat=True).first() or 0
        version = AssetVersion.objects.create(
            asset=asset, version=last + 1, origin=origin, format=AssetFormat.SPRITE,
            bytes_low=len(sprite.png) if sprite else 0,
            dimensions_mm={"width": round(width_mm, 1), "height": round(height_mm, 1), "depth": 0},
            calibration=default_calibration(profile, size_mm), validation_report=report.as_dict(),
            generator=generator, gpu_seconds=gpu_seconds,
        )  # fmt: skip
    if sprite is not None:
        version.sprite_key = storage.object_key(RAW, f"{version.public_id}-sprite", "png")
        _put(RAW, version.sprite_key, sprite.png, "image/png")
        version.thumbnails = {"front": version.sprite_key}
        version.save(update_fields=["sprite_key", "thumbnails", "updated_at"])
    VERSION_STATES.transition(version, V.AUTO_VALIDATED if report.passed else V.REJECTED, reason="validators")
    if not report.passed:
        version.reject_reason = "validators"
        version.save(update_fields=["reject_reason", "updated_at"])
    elif limits.auto_publish_sprites:
        VERSION_STATES.transition(version, V.HUMAN_APPROVED, reason="auto_publish_sprite")
        publish(version=version, actor=None)
    recompute_status(asset)
    return version


def build_version(*, product, profile: KindProfile, glb: bytes, origin: str, source_key: str, generator: dict,
                  rescale: bool, gpu_seconds: Decimal | None = None) -> AssetVersion:  # fmt: skip
    """Shared by AI output and uploaded GLBs (P6-T11): scale → template → clean → LOD → validate → thumbnails."""
    limits = settings_row()
    size_mm = required_size_mm(product, profile)
    parts = geometry.centre(geometry.load(glb))
    if profile.anchor == "NOSE_BRIDGE":
        geometry.face_front(parts)
        parts = geometry.centre(parts)
    if rescale and size_mm:
        geometry.scale_to(parts, axis=profile.scale_axis, size_mm=size_mm)
    if profile.use_temple_template:
        temple = product.dimensions.filter(key="TEMPLE_MM").values_list("value_mm", flat=True).first()
        if temple:
            parts = geometry.centre(geometry.glasses_with_template_temples(parts, temple_mm=float(temple)))
    ai_made = origin == Origin.AI_GENERATED  # artist/brand files keep their small parts (nose pads, screws)
    if ai_made:
        parts = geometry.remove_debris(parts, min_share_pct=float(limits.floating_part_pct))
    high = geometry.limit_textures(geometry.decimate(parts, limits.triangles_high), limits.texture_high)
    low = geometry.limit_textures(geometry.decimate(parts, limits.triangles_low), limits.texture_low)
    high_bytes, low_bytes = geometry.export(high), geometry.export(low)
    report = validate(parts=high, low=low, high_bytes=high_bytes, low_bytes=low_bytes, size_mm=size_mm,
                      profile=profile, limits=limits, check_debris=ai_made)  # fmt: skip
    asset = _asset_for(product, profile)
    with transaction.atomic():
        last = asset.versions.order_by("-version").values_list("version", flat=True).first() or 0
        version = AssetVersion.objects.create(
            asset=asset, version=last + 1, origin=origin, source_glb_key=source_key,
            bytes_high=len(high_bytes), bytes_low=len(low_bytes), triangles_high=geometry.triangles(high),
            triangles_low=geometry.triangles(low), dimensions_mm=geometry.extents_mm(high),
            calibration=default_calibration(profile, size_mm), validation_report=report.as_dict(),
            generator=generator, gpu_seconds=gpu_seconds,
        )  # fmt: skip
        version.glb_high_key, version.glb_low_key = _key(version, "high", "glb"), _key(version, "low", "glb")
        _put(RAW, version.glb_high_key, high_bytes, "model/gltf-binary")
        _put(RAW, version.glb_low_key, low_bytes, "model/gltf-binary")
        thumbs = {}
        for view in ("front", "side", "top"):
            thumbs[view] = _key(version, f"thumb-{view}", "png")
            _put(RAW, thumbs[view], geometry.thumbnail(low, view), "image/png")
        version.thumbnails = thumbs
        version.save()
    VERSION_STATES.transition(version, V.AUTO_VALIDATED if report.passed else V.REJECTED,
                              reason="validators")  # fmt: skip
    if not report.passed:
        version.reject_reason = "validators"
        version.save(update_fields=["reject_reason", "updated_at"])
    return version


def default_calibration(profile: KindProfile, size_mm: float | None) -> dict:
    calibration: dict[str, Any] = {
        "anchor": profile.anchor,
        "real_width_mm": size_mm,
        "scale_factor": 1.0,
        "offset_m": [round(v / 1000, 4) for v in (profile.default_offset_mm or [0.0, 0.0, 0.0])],
        "rotation_deg": list(profile.default_rotation_deg or [0, 0, 0]),
        "occluder": profile.occluder,
        "lod": {"mobile": "low", "desktop": "high"},
    }
    if profile.anchor == Anchor.BODY_CENTER:
        calibration["garment"] = {
            "tracker": "pose",
            "required_landmarks": [11, 12, 23, 24],
            "mesh": "TORSO_DEFORMABLE",
            "occlusion": ["arms", "hands", "hair"],
            "confidence_threshold": 0.65,
        }
    return calibration


def validate(
    *, parts, low, high_bytes: bytes, low_bytes: bytes, size_mm, profile: KindProfile, limits, check_debris: bool = True
) -> geometry.Report:
    """P6-T07 validators; limits from Assets → Settings."""
    report = geometry.Report()
    report.add("opens", geometry.load(high_bytes) is not None)
    report.add("appearance", geometry.has_appearance(parts))
    report.add("triangles_high", geometry.triangles(parts) <= limits.triangles_high, geometry.triangles(parts),
               limits.triangles_high)  # fmt: skip
    report.add("triangles_low", geometry.triangles(low) <= limits.triangles_low, geometry.triangles(low),
               limits.triangles_low)  # fmt: skip
    report.add("bytes_high", len(high_bytes) <= limits.bytes_high, len(high_bytes), limits.bytes_high)
    report.add("bytes_low", len(low_bytes) <= limits.bytes_low, len(low_bytes), limits.bytes_low)
    if size_mm:
        measured = float(geometry.merged(parts).extents[geometry.AXES[profile.scale_axis]] * 1000)
        off_pct = abs(measured - size_mm) / size_mm * 100
        report.add("dimensions", off_pct <= float(limits.dimension_tolerance_pct), round(measured, 1),
                   f"{size_mm} ±{limits.dimension_tolerance_pct}%")  # fmt: skip
    report.add("normals", geometry.normals_ok(parts))
    if check_debris:  # AI output only: loose generator noise; designed parts are intentional
        debris = geometry.debris_share(parts)
        report.add("floating_parts", debris <= float(limits.floating_part_pct), round(debris, 2),
                   float(limits.floating_part_pct))  # fmt: skip
    ratio = geometry.open_edge_ratio(parts)
    report.add("watertight_ish", ratio <= 0.05, round(ratio, 3), 0.05)
    report.add("anchor", profile.tryon_mode != "LIVE_3D" or profile.anchor != Anchor.NONE, profile.anchor)
    return report


# --- External GLB (P6-T11)


MAX_UPLOAD_BYTES = 50 * 1024 * 1024


def upload_glb(*, product, upload, origin: str, rescale: bool, actor, request=None) -> AssetVersion:
    if origin not in (Origin.ARTIST, Origin.PARTNER_CAD, Origin.MANUAL_UPLOAD):
        raise _invalid("origin")
    profile = profile_for(product)
    if profile is None:
        raise DomainError("UNSUPPORTED_PRODUCT", details={"kind": product.category.kind})
    if upload.size > MAX_UPLOAD_BYTES:
        raise _invalid("file", "too_large")
    data = upload.read()
    if not data.startswith(b"glTF"):
        raise _invalid("file", "not_glb")
    digest = hashlib.sha256(data).hexdigest()[:16]
    key = storage.object_key(RAW, f"{product.public_id}-upload-{digest}", "glb")
    _put(RAW, key, data, "model/gltf-binary")
    try:
        version = build_version(product=product, profile=profile, glb=data, origin=origin, source_key=key,
                                generator={"model": origin, "uploaded_by": actor.email if actor else ""},
                                rescale=rescale)  # fmt: skip
    except geometry.GeometryError as error:
        raise _invalid("file", "cannot_open") from error
    _audit("assets.glb_uploaded", version, actor, after={"origin": origin, "state": version.state}, request=request)
    recompute_status(version.asset)
    return version


# --- Review, publish, rollback (P6-T09, T12; docs/06 "Asset version")


def review(*, version: AssetVersion, decision: str, checklist: dict, notes: str, reviewer, seconds: int | None = None,
           request=None) -> AssetVersion:  # fmt: skip
    if decision not in ReviewDecision.values:
        raise _invalid("decision")
    if decision == ReviewDecision.APPROVE and not all(checklist.get(item) for item in CHECKLIST):
        raise _invalid("checklist", "checklist_incomplete")
    if decision != ReviewDecision.APPROVE and not notes.strip():
        raise _invalid("notes", "reason_required")
    target = V.HUMAN_APPROVED if decision == ReviewDecision.APPROVE else V.REJECTED
    with transaction.atomic():
        VERSION_STATES.transition(version, target, actor=reviewer, reason=decision, request=request)
        QAReview.objects.create(asset_version=version, reviewer=reviewer, decision=decision,
                                checklist={k: bool(checklist.get(k)) for k in CHECKLIST}, notes=notes.strip(),
                                seconds_spent=seconds)  # fmt: skip
        if target == V.REJECTED:
            version.reject_reason = "send_to_artist" if decision == ReviewDecision.SEND_TO_ARTIST else "reviewer"
            version.save(update_fields=["reject_reason", "updated_at"])
    recompute_status(version.asset)
    return version


def publish(*, version: AssetVersion, actor, request=None) -> AssetVersion:
    """HUMAN_APPROVED → PUBLISHED (the only way to set active_version). Each version has its own public keys,
    so browsers and the CDN never serve a stale model (no purge needed)."""
    if version.state != V.HUMAN_APPROVED:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": version.state, "to": V.PUBLISHED})
    asset = TryOnAsset.objects.select_related("active_version", "product").get(pk=version.asset_id)
    if version.format == AssetFormat.SPRITE:
        version.public_sprite_key = storage.object_key(PUBLIC, f"{version.public_id}-sprite", "png")
        _put(PUBLIC, version.public_sprite_key, _get(RAW, version.sprite_key), "image/png")
    else:
        for name in ("high", "low"):
            key = storage.object_key(PUBLIC, f"{version.public_id}-{name}", "glb")
            _put(PUBLIC, key, _get(RAW, getattr(version, f"glb_{name}_key")), "model/gltf-binary")
            setattr(version, f"public_{name}_key", key)
    version.published_at = timezone.now()
    version.save(update_fields=["public_high_key", "public_low_key", "public_sprite_key", "published_at",
                                "updated_at"])  # fmt: skip
    with transaction.atomic():
        _switch_active(asset, version, actor=actor, request=request)
    return version


def _switch_active(asset: TryOnAsset, version: AssetVersion, *, actor, request) -> None:
    previous = asset.active_version
    if previous is not None and previous.pk != version.pk:
        VERSION_STATES.transition(previous, V.RETIRED, actor=actor, reason="replaced", request=request)
    VERSION_STATES.transition(version, V.PUBLISHED, actor=actor, reason="publish", request=request)
    asset.active_version = version
    asset.mode = mode_for(asset.kind, version)
    asset.save(update_fields=["active_version", "mode", "updated_at"])
    recompute_status(asset)
    catalog_services.set_tryon_mode(product=asset.product, mode=asset.mode, actor=actor, request=request)


def mode_for(kind: str, version: AssetVersion) -> str:
    """What the shopper gets from a live version: a cut-out photo gives LIVE_2D; a 3D model gives live 3D for
    wearables and the 360-degree viewer for kinds worn nowhere (bags, shoes)."""
    if version.format == AssetFormat.SPRITE:
        return "LIVE_2D"
    profile = KindProfile.objects.filter(kind=kind).first()
    return "VIEWER_360" if profile is None or profile.anchor == "NONE" else "LIVE_3D"


def rollback(*, asset: TryOnAsset, to_version: AssetVersion, actor, request=None) -> AssetVersion:
    published = to_version.public_high_key or to_version.public_sprite_key
    if to_version.asset_id != asset.pk or to_version.state != V.RETIRED or not published:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": to_version.state, "to": V.PUBLISHED})
    with transaction.atomic():
        asset = (
            TryOnAsset.objects.select_for_update(of=("self",))
            .select_related("active_version", "product")
            .get(pk=asset.pk)
        )
        _switch_active(asset, to_version, actor=actor, request=request)
    return to_version


def unpublish(*, asset: TryOnAsset, actor, request=None) -> None:
    """Take an asset off the site (e.g. a takedown): retire the active version, product falls back to NONE."""
    with transaction.atomic():
        asset = (
            TryOnAsset.objects.select_for_update(of=("self",))
            .select_related("active_version", "product")
            .get(pk=asset.pk)
        )
        if asset.active_version is None:
            return
        VERSION_STATES.transition(asset.active_version, V.RETIRED, actor=actor, reason="unpublish", request=request)
        asset.active_version = None
        asset.save(update_fields=["active_version", "updated_at"])
        recompute_status(asset)
        catalog_services.set_tryon_mode(product=asset.product, mode="NONE", actor=actor, request=request)


def save_calibration(*, version: AssetVersion, offset_m: list[float], rotation_deg: list[float], actor,
                     request=None) -> AssetVersion:  # fmt: skip
    if version.state in (V.PUBLISHED, V.RETIRED):
        raise DomainError("CONFLICT", fields={"version": ["published_immutable"]})
    if len(offset_m) != 3 or any(abs(v) > 0.5 for v in offset_m):
        raise _invalid("offset_m")
    if len(rotation_deg) != 3 or any(abs(v) > 360 for v in rotation_deg):
        raise _invalid("rotation_deg")
    version.calibration = {**version.calibration, "offset_m": offset_m, "rotation_deg": rotation_deg}
    version.save(update_fields=["calibration", "updated_at"])
    _audit("asset_version.calibration", version, actor, after={"offset_m": offset_m, "rotation_deg": rotation_deg},
           request=request)  # fmt: skip
    return version


# --- Colour variants (P6-T10, ADR-018)


def save_material(*, version: AssetVersion, variant, overrides: dict, actor, request=None) -> MaterialVariant | None:
    if version.state in (V.PUBLISHED, V.RETIRED):
        raise DomainError("CONFLICT", fields={"version": ["published_immutable"]})
    if variant.product_id != version.asset.product_id:
        raise _invalid("variant")
    clean: dict[str, dict] = {}
    for material, values in overrides.items():
        entry: dict = {}
        if colour := values.get("base_color"):
            if not HEX.match(colour):
                raise _invalid("base_color")
            entry["base_color"] = colour.upper()
        for name in ("metalness", "roughness"):
            if values.get(name) not in (None, ""):
                value = float(values[name])
                if not 0 <= value <= 1:
                    raise _invalid(name)
                entry[name] = value
        if entry:
            clean[str(material)[:60] or "*"] = entry
    if not clean:
        MaterialVariant.objects.filter(asset_version=version, variant=variant).delete()
        return None
    row, _ = MaterialVariant.objects.update_or_create(asset_version=version, variant=variant,
                                                      defaults={"overrides": clean})  # fmt: skip
    _audit("asset_version.material", version, actor, after={"variant": variant.public_id, "overrides": clean},
           request=request)  # fmt: skip
    return row


# --- Status (docs/06: derived)


def recompute_status(asset: TryOnAsset, *, running: bool = False) -> TryOnAsset:
    if asset.active_version_id:
        status = AssetStatus.LIVE
    elif running or AssetGenerationJob.objects.filter(
        product_id=asset.product_id,
        status__in=[JobStatus.QUEUED, JobStatus.BG_REMOVAL, JobStatus.GENERATING, JobStatus.SCALING,
                    JobStatus.VALIDATING],
    ).exists():  # fmt: skip
        status = AssetStatus.GENERATING
    elif asset.versions.filter(state__in=[V.AUTO_VALIDATED, V.HUMAN_APPROVED]).exists():
        status = AssetStatus.IN_REVIEW
    else:
        last = AssetGenerationJob.objects.filter(product_id=asset.product_id).order_by("-created_at").first()
        status = AssetStatus.FAILED if last and last.status == JobStatus.FAILED else AssetStatus.MISSING
    if asset.status != status:
        asset.status = status
        asset.save(update_fields=["status", "updated_at"])
    return asset
