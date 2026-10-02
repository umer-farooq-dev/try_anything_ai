"""POST /events/batch (docs/05 §2.11): allowlisted, deduplicated, consent-aware."""

from datetime import timedelta

from django.utils import timezone

from apps.accounts import selectors as accounts_selectors
from apps.accounts.enums import ConsentPurpose
from apps.catalog import selectors as catalog_selectors
from apps.core.models import new_public_id
from apps.core.subjects import Subject, subject_hash

from . import schemas
from .models import Event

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
