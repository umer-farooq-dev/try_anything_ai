"""Read side of the asset factory: review queue, jobs, assets, tryon-config."""

from django.db.models import Avg, Count, Q

from apps.core import storage

from .enums import AssetStatus, JobStatus, VersionState
from .models import (
    AssetGenerationJob,
    AssetVersion,
    GpuServiceConfig,
    KindProfile,
    ModelRegistryEntry,
    QAReview,
    TryOnAsset,
)


def review_queue():
    return (
        AssetVersion.objects.filter(state__in=[VersionState.AUTO_VALIDATED, VersionState.HUMAN_APPROVED])
        .select_related("asset__product__brand", "asset__product__category")
        .order_by("created_at")
    )


def version(public_id: str) -> AssetVersion | None:
    return (
        AssetVersion.objects.filter(public_id=public_id)
        .select_related("asset__product__brand", "asset__product__category", "asset__product__primary_media")
        .first()
    )


def asset(public_id: str) -> TryOnAsset | None:
    return TryOnAsset.objects.filter(public_id=public_id).select_related("product", "active_version").first()


def asset_for_product(product) -> TryOnAsset | None:
    return TryOnAsset.objects.filter(product=product).select_related("active_version").first()


def preparation_readiness(product) -> dict:
    """Explain why a published product is or is not prepared, for Rizz and future mobile clients."""
    from .services import candidate_media, profile_for, required_size_mm

    profile = profile_for(product)
    asset = asset_for_product(product)
    reasons = []
    if profile is None:
        reasons.append("kind_profile_missing")
    elif not profile.live_enabled:
        reasons.append("kind_disabled")
    if candidate_media(product) is None:
        reasons.append("clean_media_missing")
    if profile is not None and required_size_mm(product, profile) is None:
        reasons.append("scale_data_missing")
    if asset is None:
        reasons.append("asset_missing")
    elif asset.active_version_id is None and asset.status != AssetStatus.GENERATING:
        reasons.append(f"asset_{asset.status.lower()}")
    return {
        "ready": asset is not None and asset.active_version_id is not None and not reasons,
        "reasons": reasons,
        "asset": asset,
    }


def console_assets(*, status: str = "", search: str = ""):
    rows = TryOnAsset.objects.select_related("product__brand", "product__category", "active_version")
    if status:
        rows = rows.filter(status=status)
    if search := search.strip():
        rows = rows.filter(Q(product__title__icontains=search) | Q(product__brand__name__icontains=search))
    return rows.order_by("-updated_at")


def jobs(*, status: str = ""):
    rows = AssetGenerationJob.objects.select_related("product__brand", "result_version")
    return (rows.filter(status=status) if status else rows).order_by("-created_at")


def job_stats() -> dict:
    rows = AssetGenerationJob.objects.all()
    done = rows.filter(status__in=[JobStatus.DONE, JobStatus.FAILED])
    return {
        "by_status": dict(rows.values_list("status").annotate(n=Count("id")).order_by()),
        "by_error": dict(done.exclude(error_code="").values_list("error_code").annotate(n=Count("id")).order_by()),
        "avg_gpu_seconds": done.aggregate(v=Avg("gpu_seconds"))["v"],
        "avg_review_seconds": QAReview.objects.aggregate(v=Avg("seconds_spent"))["v"],
        "assets_live": TryOnAsset.objects.filter(status=AssetStatus.LIVE).count(),
    }


def profiles():
    return KindProfile.objects.order_by("kind")


def registry():
    return ModelRegistryEntry.objects.order_by("purpose", "name", "-version")


def gpu_config() -> GpuServiceConfig:
    return GpuServiceConfig.objects.get_or_create(pk=1)[0]


def signed(key: str) -> str:
    """Private draft files for the console (5-minute signed URL)."""
    return storage.signed_get("ingestion-raw", key) if key else ""


def public_url(key: str) -> str:
    return storage.public_url(key) if key else ""


def published_version(public_id: str) -> AssetVersion | None:
    """A version that is live right now (alignment reports may only point at what shoppers can see)."""
    return AssetVersion.objects.filter(public_id=public_id, state=VersionState.PUBLISHED).first()


def live_enabled(kind: str) -> bool:
    """P9-T06: live try-on is switched on for this category kind (3D settings → kind rules)."""
    return KindProfile.objects.filter(kind=kind, live_enabled=True).exists()
