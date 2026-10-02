"""Read side of ingestion for the console, including source health (P3-T12)."""

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from apps.catalog import selectors as catalog_selectors
from scrapers.run import spider_names

from .enums import DeadLetterStatus, RunStatus
from .models import (
    CatalogAlert,
    CategoryMapping,
    DeadLetterRecord,
    ImportRun,
    ImportSnapshot,
    MerchantSource,
)


def console_sources(search: str = "", status: str = ""):
    rows = (
        MerchantSource.objects.select_related("brand", "policy")
        .annotate(open_dead_letters=Count("dead_letters", filter=Q(dead_letters__status=DeadLetterStatus.OPEN)))
        .order_by("name")
    )
    if search := search.strip():
        rows = rows.filter(Q(name__icontains=search) | Q(brand__name__icontains=search))
    if status:
        rows = rows.filter(status=status)
    return rows


def source(public_id: str) -> MerchantSource | None:
    return (
        MerchantSource.objects.select_related("brand", "policy", "policy__approved_by")
        .filter(public_id=public_id)
        .first()
    )


def category_mappings(source: MerchantSource):
    return CategoryMapping.objects.filter(source=source).select_related("category").order_by("source_category")


def category_mapping(source: MerchantSource, mapping_id: int) -> CategoryMapping | None:
    return CategoryMapping.objects.filter(source=source, pk=mapping_id).select_related("source").first()


def runs(source_public_id: str = "", status: str = ""):
    rows = ImportRun.objects.select_related("source").order_by("-created_at", "-id")
    if source_public_id:
        rows = rows.filter(source__public_id=source_public_id)
    if status:
        rows = rows.filter(status=status)
    return rows


def run(public_id: str) -> ImportRun | None:
    return ImportRun.objects.select_related("source").filter(public_id=public_id).first()


def dead_letters(status: str = DeadLetterStatus.OPEN, source_public_id: str = ""):
    rows = DeadLetterRecord.objects.select_related("source", "run").order_by("-created_at", "-id")
    if status:
        rows = rows.filter(status=status)
    if source_public_id:
        rows = rows.filter(source__public_id=source_public_id)
    return rows


def dead_letter(public_id: str) -> DeadLetterRecord | None:
    return DeadLetterRecord.objects.filter(public_id=public_id).first()


def schedules(source: MerchantSource) -> list[dict]:
    """The source's automatic runs for the console: kind, interval, on/off, last time Beat started one."""
    prefix = f"ingestion.sync_source:{source.public_id}:"
    return [
        {"kind": task.name.removeprefix(prefix), "every": task.interval.every if task.interval else None,
         "period": task.interval.period if task.interval else "", "enabled": task.enabled,
         "last_run_at": task.last_run_at}
        for task in PeriodicTask.objects.filter(name__startswith=prefix).select_related("interval").order_by("name")
    ]  # fmt: skip


HEALTH_WINDOWS = (1, 7, 30)  # days the console can look back over
BLOCKED_WARN = 0.1  # 403/429 share that turns a row amber; auto-pause acts at 0.2 (services.BLOCKED_RATIO)
YIELD_WARN = 0.8  # items that made it past validation, below which a row turns amber


def source_health(*, days: int = 7, now=None) -> list[dict]:
    """Per source over the last `days`: runs, failed runs, last run, yield (items stored or unchanged ÷ fetched),
    open dead letters, share of requests refused with 403/429 and products live now.
    ponytail: sums run JSON in Python; fine for pilot volumes, aggregate in SQL if runs reach the 100k."""
    since = (now or timezone.now()) - timedelta(days=days)
    rows = {
        source.pk: {"source": source, "runs": 0, "failed": 0, "last_run": None, "fetched": 0, "problems": 0,
                    "requests": 0, "blocked": 0}
        for source in console_sources()
    }  # fmt: skip
    for run in ImportRun.objects.filter(created_at__gte=since).order_by("created_at", "id"):
        row = rows.get(run.source_id)
        if row is None:
            continue
        row["runs"] += 1
        row["failed"] += run.status == RunStatus.FAILED
        row["last_run"] = run
        row["fetched"] += run.counts.get("fetched", 0)
        row["problems"] += run.counts.get("dead_lettered", 0)
        row["requests"] += sum(run.http_stats.values())
        row["blocked"] += run.http_stats.get("403", 0) + run.http_stats.get("429", 0)
    live = catalog_selectors.live_products_per_source()
    for row in rows.values():
        row["yield"] = 1 - row["problems"] / row["fetched"] if row["fetched"] else None
        row["blocked_share"] = row["blocked"] / row["requests"] if row["requests"] else None
        row["live_products"] = live.get(row["source"].pk, 0)
        row["blocked_warn"] = (row["blocked_share"] or 0) >= BLOCKED_WARN
        row["warn"] = (
            row["blocked_warn"]
            or (row["yield"] is not None and row["yield"] < YIELD_WARN)
            or row["failed"] > 0
            or row["source"].status == "PAUSED"
        )
    return sorted(rows.values(), key=lambda row: (not row["warn"], row["source"].name.lower()))


def spiders() -> list[str]:
    """Website spiders a source can use (scrapers/spiders)."""
    return spider_names()


def snapshots(source: MerchantSource) -> list[dict]:
    """The source's last-good snapshots (newest first) with what each one holds."""
    return [
        {"snapshot": row, "products": len(row.state.get("products", {})), "offers": len(row.state.get("offers", {}))}
        for row in ImportSnapshot.objects.filter(source=source).select_related("run")
    ]


def snapshot(source: MerchantSource, run_public_id: str) -> ImportSnapshot | None:
    return ImportSnapshot.objects.filter(source=source, run__public_id=run_public_id).select_related("run").first()


def alerts(*, open_only: bool = True, source_public_id: str = ""):
    rows = CatalogAlert.objects.select_related("source__brand", "run", "offer__variant__product", "acknowledged_by")
    rows = rows.filter(acknowledged_at=None) if open_only else rows
    rows = rows.filter(source__public_id=source_public_id) if source_public_id else rows
    return rows.order_by("-created_at", "-id")


def alert(pk: int) -> CatalogAlert | None:
    return CatalogAlert.objects.select_related("source", "offer__variant__product").filter(pk=pk).first()
