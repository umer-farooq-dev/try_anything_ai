"""Read side for the console: partners, expiring agreements and the takedown SLA board (P11-T07)."""

from datetime import timedelta

from django.utils import timezone

from apps.core import selectors as core

from .models import BrandPartner, PartnerAgreement, SourceMigration


def partners():
    return BrandPartner.objects.select_related("brand", "owner").order_by("brand__name")


def partner(public_id: str) -> BrandPartner | None:
    return BrandPartner.objects.select_related("brand", "owner").filter(public_id=public_id).first()


def expiring_agreements(days: int):
    """Agreements ending within `days` (not yet ended) — the expiry alert list."""
    now = timezone.now()
    return (PartnerAgreement.objects.filter(ends_at__gt=now, ends_at__lte=now + timedelta(days=days))
            .select_related("partner__brand").order_by("ends_at"))  # fmt: skip


def migrations(source_ids) -> list:
    return list(SourceMigration.objects.filter(source_id__in=source_ids).select_related("source", "target")
                .order_by("-created_at"))  # fmt: skip


def takedowns(*, sla_hours: int, limit: int = 100) -> list[dict]:
    """Source takedowns from the audit trail: requested → done, and whether it met the SLA (docs/07 F10)."""
    events = core.audit_events().filter(action__in=["source.takedown_requested", "source.takedown_done"])
    done = {e.target_public_id: e.created_at for e in events.filter(action="source.takedown_done")}
    rows = []
    now = timezone.now()
    for event in events.filter(action="source.takedown_requested")[:limit]:
        finished = done.get(event.target_public_id)
        hours = ((finished or now) - event.created_at).total_seconds() / 3600
        rows.append({"source": event.target_public_id, "reason": (event.after or {}).get("reason", ""),
                     "requested_at": event.created_at, "done_at": finished, "hours": round(hours, 1),
                     "within_sla": hours <= sla_hours})  # fmt: skip
    return rows
