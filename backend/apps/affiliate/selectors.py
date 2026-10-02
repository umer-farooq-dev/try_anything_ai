"""Console report (P4-T09): outbound clicks per brand, destination and day."""

from datetime import timedelta

from django.db.models import Count, F
from django.db.models.functions import TruncDate
from django.utils import timezone

from .models import AffiliateClick


def click_report(days: int) -> dict:
    rows = AffiliateClick.objects.filter(created_at__gte=timezone.now() - timedelta(days=days))
    brand = "offer__variant__product__brand__name"
    return {
        "total": rows.count(),
        "viewers": rows.exclude(subject_hash="").values("subject_hash").distinct().count(),
        "by_brand": list(rows.values(name=F(brand)).annotate(clicks=Count("id")).order_by("-clicks", "name")[:50]),
        "by_domain": list(rows.values("destination_domain").annotate(clicks=Count("id")).order_by("-clicks")[:50]),
        "by_country": list(rows.values("country").annotate(clicks=Count("id")).order_by("-clicks")[:50]),
        "by_day": list(
            rows.annotate(day=TruncDate("created_at")).values("day").annotate(clicks=Count("id")).order_by("-day")
        ),
    }
