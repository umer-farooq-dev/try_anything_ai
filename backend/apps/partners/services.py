"""Brand partner program (Phase 11): partner status, agreements and the end-of-agreement rights flow, aggregate
reports (no user data, small counts suppressed), demo links, partner 3D uploads and the source migration record."""

from datetime import date, datetime, timedelta

from django.core import signing
from django.db import transaction
from django.db.models import Q
from django.template.loader import render_to_string
from django.utils import timezone

from apps.analytics import selectors as analytics
from apps.assets import services as assets
from apps.assets.enums import Origin
from apps.catalog import selectors as catalog
from apps.core import storage
from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.core.state import StateMachine
from apps.ingestion import services as ingestion

from .enums import PartnerStatus
from .models import RIGHTS, BrandPartner, BrandReport, PartnerAgreement, PartnerSettings, SourceMigration

P = PartnerStatus
PARTNER_STATES = StateMachine(
    {
        P.PROSPECT: {P.NEGOTIATING},
        P.NEGOTIATING: {P.ACTIVE},
        P.ACTIVE: {P.PAUSED, P.ENDED},
        P.PAUSED: {P.ACTIVE, P.ENDED},
        P.ENDED: set(),
    },
    action_prefix="partner",
)  # docs/06 Brand partner
DEMO_SALT = "partner-demo"


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action: str, target, actor, *, before=None, after=None, request=None) -> None:
    record_audit(action=action, target_type=target._meta.label_lower,
                 target_public_id=getattr(target, "public_id", str(target.pk)), actor=actor, before=before,
                 after=after, request=request)  # fmt: skip


def settings_row() -> PartnerSettings:
    return PartnerSettings.objects.get_or_create(pk=1)[0]


SETTING_LIMITS = {"min_cohort": (5, 1000), "expiry_warning_days": (1, 365), "demo_link_days": (1, 90),
                  "takedown_sla_hours": (1, 168)}  # fmt: skip


def save_settings(*, data: dict, actor, request=None) -> PartnerSettings:
    row = settings_row()
    before = {name: getattr(row, name) for name in SETTING_LIMITS}
    for name, (low, high) in SETTING_LIMITS.items():
        try:
            value = int(data[name])
        except (KeyError, TypeError, ValueError):
            raise _invalid(name) from None
        if not low <= value <= high:
            raise _invalid(name, "out_of_range")
        setattr(row, name, value)
    row.save()
    _audit("partners.settings", row, actor, before=before, after={n: getattr(row, n) for n in SETTING_LIMITS},
           request=request)  # fmt: skip
    return row


# --- Partners and agreements (P11-T01)


def _contact(contact: dict) -> dict:
    cleaned = {key: str(contact.get(key) or "").strip()[:200] for key in ("name", "email", "phone")}
    if cleaned["email"] and "@" not in cleaned["email"]:
        raise _invalid("email")
    return cleaned


def create_partner(*, brand, contact: dict, owner, actor, request=None) -> BrandPartner:
    if BrandPartner.objects.filter(brand=brand).exists():
        raise DomainError("ALREADY_EXISTS")
    partner = BrandPartner.objects.create(brand=brand, contact=_contact(contact), owner=owner)
    _audit("partner.created", partner, actor, after={"brand": brand.public_id}, request=request)
    return partner


def update_partner(*, partner: BrandPartner, contact: dict, owner, actor, request=None) -> BrandPartner:
    partner.contact, partner.owner = _contact(contact), owner
    partner.save(update_fields=["contact", "owner", "updated_at"])
    _audit("partner.updated", partner, actor, after={"owner": getattr(owner, "public_id", "")}, request=request)
    return partner


def move_partner(*, partner: BrandPartner, to: str, actor, request=None) -> BrandPartner:
    with transaction.atomic():
        PARTNER_STATES.transition(partner, to, actor=actor, request=request)
        if to == P.ENDED:
            for agreement in partner.agreements.filter(rights_revoked_at__isnull=True):
                _end_agreement(agreement, actor=actor, request=request)
    return partner


def _rights(raw: dict) -> dict:
    return {right: bool(raw.get(right)) for right in RIGHTS}


def save_agreement(*, partner: BrandPartner, agreement: PartnerAgreement | None, rights: dict, commission_terms: str,
                   starts_at: datetime, ends_at: datetime | None, actor, request=None) -> PartnerAgreement:  # fmt: skip
    if ends_at is not None and ends_at <= starts_at:
        raise _invalid("ends_at", "before_start")
    agreement = agreement or PartnerAgreement(partner=partner)
    agreement.rights, agreement.commission_terms = _rights(rights), commission_terms.strip()[:5000]
    agreement.starts_at, agreement.ends_at = starts_at, ends_at
    if ends_at is None or ends_at > timezone.now():
        agreement.rights_revoked_at = None  # extended: the end flow may run again later
    agreement.save()
    _audit("partner.agreement_saved", partner, actor,
           after={"rights": agreement.rights, "starts_at": str(starts_at), "ends_at": str(ends_at)},
           request=request)  # fmt: skip
    return agreement


def _active_agreement(partner: BrandPartner, now) -> PartnerAgreement | None:
    live = Q(ends_at__isnull=True) | Q(ends_at__gt=now)
    return partner.agreements.filter(live, starts_at__lte=now).first()


def _end_agreement(agreement: PartnerAgreement, *, actor=None, request=None) -> int:
    """The agreement is over: rights it granted for media end per policy, unless a newer agreement still runs.
    → stored image copies deleted."""
    partner = agreement.partner
    deleted = 0
    still_covered = _active_agreement(partner, timezone.now()) if partner.status != P.ENDED else None
    if agreement.rights.get("media_display") and still_covered is None:
        deleted = ingestion.revoke_partner_media(brand=partner.brand, actor=actor, request=request)
    agreement.rights_revoked_at = timezone.now()
    agreement.save(update_fields=["rights_revoked_at", "updated_at"])
    _audit("partner.agreement_ended", partner, actor, after={"media_revoked": deleted}, request=request)
    return deleted


def end_expired_agreements(*, now=None) -> int:
    """Beat (daily): agreements past `ends_at` run the end flow once. → agreements processed."""
    now = now or timezone.now()
    due = PartnerAgreement.objects.filter(ends_at__lte=now, rights_revoked_at__isnull=True).select_related(
        "partner__brand"
    )
    count = 0
    for agreement in due:
        with transaction.atomic():
            _end_agreement(agreement)
        count += 1
    return count


# --- Reports (P11-T02/T03)


def _suppress(value, minimum: int):
    """docs/09: aggregate only; a count below the minimum cohort is shown as "<N", never the number."""
    return value if isinstance(value, int) and value >= minimum else f"<{minimum}"


def report_metrics(*, partner: BrandPartner, start: date, end: date) -> dict:
    """Metrics JSON (phase-11 P11-T02) from aggregates only. Conversions need affiliate-network postbacks, which
    are not connected yet, so they are reported as not tracked (null)."""
    minimum = settings_row().min_cohort
    rows = analytics.funnel_by_product(partner.brand_id, start, end)
    totals = {name: sum(row[name] or 0 for row in rows) for name in analytics.METRICS}
    activity = analytics.brand_activity(partner.brand_id, start, end)
    colors: dict[str, int] = {}
    for product_id, families in catalog.colors_of([row["product_id"] for row in rows]).items():
        views = next(row["views"] or 0 for row in rows if row["product_id"] == product_id)
        for family in families:
            colors[family] = colors.get(family, 0) + views
    top = [row for row in rows if (row["views"] or 0) >= minimum][:10]
    return {
        "period": {"start": start.isoformat(), "end": end.isoformat()},
        "views": _suppress(activity["brand_views"] + totals["views"], minimum),
        "pdp_views": _suppress(totals["views"], minimum),
        "tryon_starts": _suppress(totals["tryon_starts"], minimum),
        "tryon_renders": _suppress(totals["tryon_renders"], minimum),
        "vton_results": _suppress(totals["vton_results"], minimum),
        "saves": _suppress(totals["saves"], minimum),
        "outbound_clicks": _suppress(totals["outbound_clicks"], minimum),
        "conversions": None,
        "top_products": [{"title": row["product__title"], "views": _suppress(row["views"], minimum),
                          "tryon_starts": _suppress(row["tryon_starts"], minimum),
                          "saves": _suppress(row["saves"], minimum),
                          "outbound_clicks": _suppress(row["outbound_clicks"], minimum)} for row in top],
        "top_colors": [{"color": color, "views": views}
                       for color, views in sorted(colors.items(), key=lambda i: (-i[1], i[0])) if views >= minimum][:5],
        "device_mix": {device: _suppress(n, minimum) for device, n in sorted(activity["devices"].items())},
    }  # fmt: skip


def generate_report(*, partner: BrandPartner, start: date, end: date, actor, request=None) -> BrandReport:
    if end < start:
        raise _invalid("period_end", "before_start")
    if end > timezone.now().date() or (end - start).days > 366:
        raise _invalid("period_end", "out_of_range")
    report = BrandReport.objects.create(partner=partner, period_start=start, period_end=end, generated_by=actor,
                                        metrics=report_metrics(partner=partner, start=start, end=end))  # fmt: skip
    html = render_to_string("partners/report_export.html", {"report": report, "brand": partner.brand,
                                                             "m": report.metrics})  # fmt: skip
    report.object_key = storage.object_key("exports", report.public_id, "html")
    storage.client().put_object(Bucket=storage.bucket_name("exports"), Key=report.object_key, Body=html.encode(),
                                ContentType="text/html; charset=utf-8")  # fmt: skip
    report.save(update_fields=["object_key"])
    _audit("partner.report_generated", partner, actor,
           after={"report": report.public_id, "start": str(start), "end": str(end)}, request=request)  # fmt: skip
    return report


def report_link(report: BrandReport) -> str:
    """A short-lived signed link to the exported report (ADR-008: exports are never public)."""
    return storage.signed_get("exports", report.object_key)


# --- Demo links (P11-T04)


def demo_token(partner: BrandPartner) -> str:
    return signing.dumps({"p": partner.public_id}, salt=DEMO_SALT)


def demo_partner(token: str) -> BrandPartner | None:
    """The partner behind a demo link while it is valid (signed, not expired, partner not ENDED)."""
    try:
        data = signing.loads(token, salt=DEMO_SALT, max_age=timedelta(days=settings_row().demo_link_days))
    except signing.BadSignature:
        return None
    return BrandPartner.objects.filter(public_id=data.get("p")).exclude(status=P.ENDED).select_related("brand").first()


# --- Partner 3D files (P11-T06) and source migration (P11-T05)


def upload_partner_model(*, partner: BrandPartner, product_slug: str, upload, rescale: bool, actor, request=None):
    """The partner's own 3D file goes through the Asset Factory upload path (origin PARTNER_CAD): the same checks,
    and a reviewer still approves it before it is published (docs/06)."""
    if partner.status != P.ACTIVE:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": partner.status, "to": "UPLOAD"})
    product = catalog.console_products(brand=partner.brand.public_id).filter(slug=product_slug.strip()).first()
    if product is None:
        raise _invalid("product", "not_found")
    return assets.upload_glb(product=product, upload=upload, origin=Origin.PARTNER_CAD, rescale=rescale,
                             actor=actor, request=request)  # fmt: skip


def migrate_source(*, source, target, actor, request=None) -> SourceMigration:
    result = ingestion.migrate_source(source=source, target=target, actor=actor, request=request)
    return SourceMigration.objects.create(source=source, target=target, matched=result["matched"],
                                          new_items=result["new_items"], unmatched=result["unmatched"],
                                          created_by=actor)  # fmt: skip
