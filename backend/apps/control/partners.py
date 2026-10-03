"""Control console → Partners (Phase 11): partner records, agreements, brand reports, demo links, partner 3D files,
moving a brand from scraping to its official API, and the takedown SLA board. Writes need re-auth (docs/09 §3)."""

import re
from datetime import date, datetime, time

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.accounts import selectors as accounts
from apps.catalog import selectors as catalog
from apps.core.exceptions import DomainError
from apps.ingestion import selectors as ingestion
from apps.partners import selectors, services
from apps.partners.models import RIGHTS, PartnerAgreement

from .access import reauth_required, staff_required
from .assets import _error_key, _say

_SLUG = re.compile(r"/p/([\w-]+)/?")


def _date(raw: str) -> date | None:
    try:
        return date.fromisoformat(raw)
    except ValueError:
        return None


def _moment(raw: str) -> datetime | None:
    day = _date(raw)
    return datetime.combine(day, time.min, tzinfo=timezone.get_current_timezone()) if day else None


def _contact(post) -> dict:
    return {key: post.get(f"contact_{key}", "") for key in ("name", "email", "phone")}


def _owner(post):
    owner_id = post.get("owner", "")
    return next((u for u in accounts.staff_users() if str(u.pk) == owner_id), None)


def _done(request, exc: DomainError | None, target: str, *args):
    if exc is None:
        _say(request, messages.SUCCESS, "control.catalog.saved")
    else:
        _say(request, messages.ERROR, _error_key(exc))
    return redirect(target, *args)


@staff_required("partners.view_brandpartner")
def partner_list(request):
    if request.method == "POST":
        if not request.user.has_perm("partners.add_brandpartner"):
            raise Http404
        brand = catalog.brand(request.POST.get("brand", ""))
        if brand is None:
            return _done(request, DomainError("VALIDATION_ERROR", fields={"brand": ["not_found"]}), "control:partners")
        try:
            partner = services.create_partner(brand=brand, contact=_contact(request.POST), owner=_owner(request.POST),
                                              actor=request.user, request=request)  # fmt: skip
        except DomainError as exc:
            return _done(request, exc, "control:partners")
        return _done(request, None, "control:partner", partner.public_id)
    days = services.settings_row().expiry_warning_days
    taken = {p.brand_id for p in selectors.partners()}
    context = {"partners": selectors.partners(), "expiring": selectors.expiring_agreements(days), "days": days,
               "brands": [b for b in catalog.console_brands() if b.pk not in taken],
               "staff": accounts.staff_users()}  # fmt: skip
    return render(request, "control/pages/partners/list.html", context)


def _partner(public_id):
    found = selectors.partner(public_id)
    if found is None:
        raise Http404
    return found


@staff_required("partners.view_brandpartner")
def partner_detail(request, public_id):
    partner = _partner(public_id)
    sources = list(ingestion.console_sources().filter(brand=partner.brand))
    reports = list(partner.reports.all()[:20])
    context = {
        "partner": partner,
        "moves": sorted(services.PARTNER_STATES.transitions.get(partner.status, set())),
        "agreements": list(partner.agreements.all()),
        "rights": RIGHTS,
        "reports": reports,
        "sources": sources,
        "migrations": selectors.migrations([s.pk for s in sources]),
        "staff": accounts.staff_users(),
        "today": timezone.now().date(),
        "demo_url": request.build_absolute_uri(reverse("website:partner_demo", args=[services.demo_token(partner)]))
        if request.GET.get("demo")
        else "",
        "demo_days": services.settings_row().demo_link_days,
    }
    return render(request, "control/pages/partners/detail.html", context)


@staff_required("partners.change_brandpartner")
@require_POST
@reauth_required
def partner_update(request, public_id):
    partner = _partner(public_id)
    try:
        if to := request.POST.get("to"):
            services.move_partner(partner=partner, to=to, actor=request.user, request=request)
        else:
            services.update_partner(partner=partner, contact=_contact(request.POST), owner=_owner(request.POST),
                                    actor=request.user, request=request)  # fmt: skip
    except DomainError as exc:
        return _done(request, exc, "control:partner", public_id)
    return _done(request, None, "control:partner", public_id)


@staff_required("partners.change_partneragreement")
@require_POST
@reauth_required
def agreement_save(request, public_id):
    partner = _partner(public_id)
    agreement = None
    if pk := request.POST.get("agreement"):
        agreement = PartnerAgreement.objects.filter(partner=partner, pk=pk).first()
    starts = _moment(request.POST.get("starts_at", ""))
    if starts is None:
        return _done(request, DomainError("VALIDATION_ERROR", fields={"starts_at": ["invalid"]}), "control:partner",
                     public_id)  # fmt: skip
    try:
        services.save_agreement(partner=partner, agreement=agreement,
                                rights={r: request.POST.get(f"right_{r}") == "on" for r in RIGHTS},
                                commission_terms=request.POST.get("commission_terms", ""), starts_at=starts,
                                ends_at=_moment(request.POST.get("ends_at", "")), actor=request.user,
                                request=request)  # fmt: skip
    except DomainError as exc:
        return _done(request, exc, "control:partner", public_id)
    return _done(request, None, "control:partner", public_id)


@staff_required("partners.add_brandreport")
@require_POST
@reauth_required
def report_generate(request, public_id):
    partner = _partner(public_id)
    start, end = _date(request.POST.get("period_start", "")), _date(request.POST.get("period_end", ""))
    if start is None or end is None:
        return _done(request, DomainError("VALIDATION_ERROR", fields={"period": ["invalid"]}), "control:partner",
                     public_id)  # fmt: skip
    try:
        services.generate_report(partner=partner, start=start, end=end, actor=request.user, request=request)
    except DomainError as exc:
        return _done(request, exc, "control:partner", public_id)
    return _done(request, None, "control:partner", public_id)


@staff_required("partners.view_brandreport")
def report_download(request, public_id, report_id):
    report = _partner(public_id).reports.filter(public_id=report_id).first()
    if report is None or not report.object_key:
        raise Http404
    return redirect(services.report_link(report))


@staff_required("partners.change_brandpartner")
@require_POST
@reauth_required
def partner_upload(request, public_id):
    partner = _partner(public_id)
    raw = request.POST.get("product", "")
    match = _SLUG.search(raw)
    if "file" not in request.FILES:
        return _done(request, DomainError("VALIDATION_ERROR", fields={"file": ["required"]}), "control:partner",
                     public_id)  # fmt: skip
    try:
        version = services.upload_partner_model(partner=partner, product_slug=match.group(1) if match else raw,
                                                upload=request.FILES["file"],
                                                rescale=request.POST.get("rescale") == "on", actor=request.user,
                                                request=request)  # fmt: skip
    except DomainError as exc:
        return _done(request, exc, "control:partner", public_id)
    _say(request, messages.SUCCESS, "control.partners.uploaded")
    return redirect("control:asset_version", version.public_id)


@staff_required("partners.add_sourcemigration")
@require_POST
@reauth_required
def source_migrate(request, public_id):
    partner = _partner(public_id)
    sources = {s.public_id: s for s in ingestion.console_sources().filter(brand=partner.brand)}
    old, new = sources.get(request.POST.get("source", "")), sources.get(request.POST.get("target", ""))
    if old is None or new is None:
        return _done(request, DomainError("VALIDATION_ERROR", fields={"target": ["not_found"]}), "control:partner",
                     public_id)  # fmt: skip
    try:
        services.migrate_source(source=old, target=new, actor=request.user, request=request)
    except DomainError as exc:
        return _done(request, exc, "control:partner", public_id)
    return _done(request, None, "control:partner", public_id)


@staff_required("partners.view_brandpartner")
def takedowns(request):
    sla = services.settings_row().takedown_sla_hours
    return render(request, "control/pages/partners/takedowns.html",
                  {"rows": selectors.takedowns(sla_hours=sla), "sla": sla})  # fmt: skip


@staff_required("partners.change_partnersettings")
def partner_settings(request):
    row = services.settings_row()
    if request.method == "POST":
        try:
            services.save_settings(data=request.POST, actor=request.user, request=request)
        except DomainError as exc:
            return _done(request, exc, "control:partner_settings")
        return _done(request, None, "control:partner_settings")
    fields = [(name, low, high, getattr(row, name)) for name, (low, high) in services.SETTING_LIMITS.items()]
    return render(request, "control/pages/partners/settings.html", {"fields": fields})
