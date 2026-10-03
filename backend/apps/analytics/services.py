"""POST /events/batch (docs/05 §2.11): allowlisted, deduplicated, consent-aware."""

from datetime import UTC, date, datetime, time, timedelta

from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from apps.accounts import selectors as accounts_selectors
from apps.accounts.enums import ConsentPurpose
from apps.affiliate import selectors as affiliate
from apps.catalog import selectors as catalog_selectors
from apps.core.models import new_public_id
from apps.core.subjects import Subject, subject_hash
from apps.tryon import selectors as tryon

from . import schemas
from .enums import EventName
from .models import DailyFunnel, Event

CLOCK_SKEW = timedelta(days=1)  # occurred_at outside [now - 1 day, now + 1 day] is clamped to now


def analytics_allowed(subject: Subject | None) -> bool:
    if subject is None:
        return False
    state = accounts_selectors.consent_state(subject)
    return any(s["purpose"] == ConsentPurpose.ANALYTICS and s["up_to_date"] for s in state)


def record_batch(
    *, subject: Subject | None, session_id: str, events: list[dict], device_class: str, app_version: str
) -> int:
    """Stores the events this viewer may send; returns how many were new. Non-essential events need consent."""
    if not analytics_allowed(subject):
        events = [e for e in events if e["name"] in schemas.ESSENTIAL]
    products, brands = catalog_selectors.ids_by_public_id(
        products={e["product"] for e in events if e.get("product")},
        brands={e["brand"] for e in events if e.get("brand")},
    )
    now = timezone.now()
    who = subject_hash(subject)
    rows = [
        Event(
            public_id=new_public_id(Event.PUBLIC_ID_PREFIX),
            event_id=e["event_id"],
            name=e["name"],
            subject_hash=who,
            session_id=session_id,
            product_id=products.get(e.get("product") or ""),
            brand_id=brands.get(e.get("brand") or ""),
            properties=schemas.clean(e["name"], e.get("properties") or {}),
            device_class=device_class,
            app_version=app_version,
            occurred_at=e["occurred_at"] if abs(e["occurred_at"] - now) <= CLOCK_SKEW else now,
        )
        for e in events
    ]
    before = Event.objects.count() if rows else 0
    Event.objects.bulk_create(rows, ignore_conflicts=True)
    return Event.objects.count() - before if rows else 0


# --- Daily funnel (P10-T05)

EVENT_METRICS = {EventName.PDP_VIEW: "views", EventName.VTON_RESULT_VIEWED: "vton_results",
                 EventName.FAVORITE_ADD: "saves", EventName.LOOK_SAVE: "saves"}  # fmt: skip


@transaction.atomic
def build_funnel(day: date) -> int:
    """Rebuilds one UTC day (idempotent: the day's rows are replaced). → rows written."""
    start = datetime.combine(day, time.min, tzinfo=UTC)
    end = start + timedelta(days=1)
    counts: dict[int, dict[str, int]] = {}

    def add(product_id, metric, n):
        if product_id is not None and n:
            row = counts.setdefault(product_id, {})
            row[metric] = row.get(metric, 0) + n

    events = Event.objects.filter(occurred_at__gte=start, occurred_at__lt=end, name__in=list(EVENT_METRICS),
                                  product__isnull=False)  # fmt: skip
    for row in events.values("product_id", "name").annotate(n=Count("id")):
        add(row["product_id"], EVENT_METRICS[row["name"]], row["n"])
    for product_id, sessions in tryon.sessions_per_product(start, end).items():
        add(product_id, "tryon_starts", sessions["started"])
        add(product_id, "tryon_renders", sessions["rendered"])
    for product_id, clicks in affiliate.clicks_per_product(start, end).items():
        add(product_id, "outbound_clicks", clicks)
    brands = catalog_selectors.brand_ids_of(counts)
    DailyFunnel.objects.filter(day=day).delete()
    DailyFunnel.objects.bulk_create(
        DailyFunnel(day=day, product_id=pid, brand_id=brands[pid], **metrics)
        for pid, metrics in counts.items()
        if pid in brands
    )
    return len(counts)
