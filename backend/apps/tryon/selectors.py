"""Read side for the console: live try-on rates (exit gate dashboard), device QA rows and alignment reports."""

from datetime import timedelta

from django.db.models import Avg, Count, Q
from django.utils import timezone

from .enums import SessionStatus
from .models import AlignmentReport, DeviceCheck, TryOnSession

S = SessionStatus


def session_stats(*, days: int) -> dict:
    """Start → render → complete rates per category kind, failure reasons, fps and startup time (P7-T09)."""
    rows = TryOnSession.objects.filter(started_at__gte=timezone.now() - timedelta(days=days))
    by_kind = list(
        rows.values("kind")
        .annotate(
            started=Count("id"),
            rendered=Count("id", filter=Q(rendered_at__isnull=False)),
            completed=Count("id", filter=Q(status=S.COMPLETED)),
            failed=Count("id", filter=Q(status=S.FAILED)),
            avg_fps=Avg("avg_fps"),
            avg_startup_ms=Avg("startup_ms"),
        )
        .order_by("kind")
    )
    for row in by_kind:
        row["render_rate"] = round(100 * row["rendered"] / row["started"], 1) if row["started"] else 0
        row["complete_rate"] = round(100 * row["completed"] / row["started"], 1) if row["started"] else 0
    failures = list(
        rows.filter(status=S.FAILED).values("failure_reason").annotate(count=Count("id")).order_by("-count")
    )
    devices = list(
        rows.values("device_class").annotate(count=Count("id"), avg_fps=Avg("avg_fps")).order_by("device_class")
    )
    return {"by_kind": by_kind, "failures": failures, "devices": devices}


def alignment_reports(*, open_only: bool = True):
    rows = AlignmentReport.objects.select_related("asset_version__asset__product__brand")
    return rows.filter(resolved_at__isnull=True) if open_only else rows


def device_checks(version):
    return DeviceCheck.objects.filter(asset_version=version).select_related("checked_by")


def sessions_per_product(start, end) -> dict[int, dict]:
    """P10-T05 funnel: {product id: {"started": n, "rendered": n}} for sessions started in [start, end)."""
    rows = (
        TryOnSession.objects.filter(started_at__gte=start, started_at__lt=end)
        .values("product_id")
        .annotate(started=Count("id"), rendered=Count("id", filter=Q(rendered_at__isnull=False)))
    )
    return {row["product_id"]: {"started": row["started"], "rendered": row["rendered"]} for row in rows}


def garment3d_config(product) -> dict | None:
    """ADR-038: what the live 3D garment page needs, or None when the product cannot be shown that way (switch off,
    no template, no published texture). Textures are keyed by variant public_id; "" = the whole product."""
    from apps.core import storage

    from .enums import GarmentTextureStatus
    from .models import GarmentTexture, LiveSettings

    row = LiveSettings.objects.filter(pk=1).first()
    if row is None or not row.garment3d_enabled or not row.garment_template_key:
        return None
    published = GarmentTexture.objects.filter(product=product, status=GarmentTextureStatus.PUBLISHED)
    textures = {
        (t.variant.public_id if t.variant is not None else ""): storage.public_url(t.image_key)
        for t in published.select_related("variant")
    }
    if not textures:
        return None
    return {"template_url": storage.public_url(row.garment_template_key), "textures": textures,
            "calibration": row.garment3d}  # fmt: skip
