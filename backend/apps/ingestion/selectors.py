"""Read side of ingestion for the console. Source health dashboards (yield, error ratios) arrive with P3-T12."""

from django.db.models import Count, Q
from django_celery_beat.models import PeriodicTask

from .enums import DeadLetterStatus
from .models import CategoryMapping, DeadLetterRecord, ImportRun, MerchantSource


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
