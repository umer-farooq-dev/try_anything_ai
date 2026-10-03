"""Read side: the daily funnel (P10-T05) for the console and partner reports, and popularity for the ranker."""

from datetime import date

from django.db.models import F, Sum

from .models import DailyFunnel

METRICS = ("views", "tryon_starts", "tryon_renders", "vton_results", "saves", "outbound_clicks")


def popularity(product_ids: list[int], *, since) -> dict[int, int]:
    """{product id: views + saves since `since`} from the funnel table (cheap; the ranker's popularity signal)."""
    rows = (DailyFunnel.objects.filter(product_id__in=product_ids, day__gte=since.date()).values("product_id")
            .annotate(score=Sum(F("views") + F("saves"))))  # fmt: skip
    return {row["product_id"]: row["score"] or 0 for row in rows}


def _totals(rows):
    return rows.annotate(**{name: Sum(name) for name in METRICS})


def funnel_by_brand(start: date, end: date) -> list[dict]:
    rows = DailyFunnel.objects.filter(day__gte=start, day__lte=end).values(
        "brand_id", "brand__public_id", "brand__name", "brand__slug"
    )
    return list(_totals(rows).order_by("-views", "brand__name"))


def funnel_by_product(brand_id: int, start: date, end: date) -> list[dict]:
    rows = DailyFunnel.objects.filter(brand_id=brand_id, day__gte=start, day__lte=end)
    return list(_totals(rows.values("product_id", "product__title", "product__slug")).order_by("-views", "product_id"))


def funnel_total(start: date, end: date) -> dict:
    return DailyFunnel.objects.filter(day__gte=start, day__lte=end).aggregate(**{n: Sum(n) for n in METRICS})
