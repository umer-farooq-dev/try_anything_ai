"""Control console → Sources (P3-T02): merchant sources, their legal policy, category mappings, import runs and
the dead-letter queue. Writes go through ingestion.services; approving a policy needs Super Admin + re-auth."""

from datetime import datetime, time

from django.contrib import messages
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.catalog import selectors as catalog
from apps.core.exceptions import DomainError
from apps.ingestion import selectors as ingestion
from apps.ingestion import services as ingestion_services
from apps.ingestion.adapters import ADAPTERS
from apps.ingestion.adapters import registry as connector_registry
from apps.ingestion.enums import DeadLetterStatus, RunStatus, ShipScope, SourceStatus, SourceType
from apps.localization import selectors as l10n

from .access import reauth_response, staff_required
from .forms import PolicyForm, SourceForm


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code, **params))


def _error_key(error: DomainError) -> str:
    if error.code == "INVALID_STATE_TRANSITION":
        return "control.sources.error.invalid_transition"
    codes = [code for values in error.fields.values() for code in values]
    return f"control.sources.error.{codes[0]}" if codes else "control.sources.error.invalid"


def _lines(value: str) -> list[str]:
    return [part.strip() for part in value.replace(",", "\n").splitlines() if part.strip()]


def _source_or_404(public_id):
    source = ingestion.source(public_id)
    if source is None:
        raise Http404
    return source


# --- Sources


@staff_required("ingestion.view_merchantsource")
def sources(request):
    search, status = request.GET.get("q", ""), request.GET.get("status", "")
    page = Paginator(ingestion.console_sources(search, status), 50).get_page(request.GET.get("page"))
    context = {"sources": page, "search": search, "status": status, "statuses": SourceStatus.values}
    return render(request, "control/pages/sources/sources.html", context)


def _form_page(request, form, source=None, error=None):
    context = {
        "form": form,
        "source": source,
        "error": error,
        "brands": catalog.console_brands(),
        "types": SourceType.values,
        "adapters": sorted(ADAPTERS),
        "connectors": connector_registry(),
        "spiders": ingestion.spiders(),
        "scopes": ShipScope.values,
        "languages": l10n.console_languages(),
    }
    return render(request, "control/pages/sources/source_form.html", context)


def _save(request, source=None):
    form = SourceForm(request.POST)
    if not form.is_valid():
        return _form_page(request, form, source, "control.sources.error.invalid")
    data = dict(form.cleaned_data)
    schedule = {key: data.pop(key) for key in ingestion_services.SCHEDULE_KEYS}
    for key in ("allowed_domains", "js_rendered_patterns", "ship_countries"):
        data[key] = _lines(data[key])
    data["brand"] = catalog.brand(data["brand"])
    try:
        saved = ingestion_services.save_source(
            **data, schedule=schedule, source=source, actor=request.user, request=request
        )
    except DomainError as error:
        return _form_page(request, form, source, _error_key(error))
    _say(request, messages.SUCCESS, "control.sources.saved")
    return redirect("control:source_detail", public_id=saved.public_id)


@staff_required("ingestion.add_merchantsource")
def source_new(request):
    if request.method == "POST":
        return _save(request)
    initial = {"type": SourceType.AFFILIATE_FEED, "max_concurrency": 1, "download_delay_s": "2.0"}
    initial |= {"stale_after_hours": 48, "price_change_alert_percent": 50, "catalog_drop_alert_percent": 30}
    initial |= {"price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7}
    initial |= {"content_language": l10n.defaults()[0], "ship_scope": ShipScope.LISTED}
    return _form_page(request, SourceForm(initial=initial))


@staff_required("ingestion.change_merchantsource")
def source_edit(request, public_id):
    source = _source_or_404(public_id)
    if request.method == "POST":
        return _save(request, source)
    initial = {name: getattr(source, name) for name in SourceForm.base_fields if hasattr(source, name)}
    initial |= source.schedule | {"brand": source.brand.public_id}
    for key in ("allowed_domains", "js_rendered_patterns", "ship_countries"):
        initial[key] = "\n".join(getattr(source, key))
    return _form_page(request, SourceForm(initial=initial), source)


@staff_required("ingestion.view_merchantsource")
def source_detail(request, public_id):
    source = _source_or_404(public_id)
    context = {
        "source": source,
        "policy": source.policy,
        "policy_valid": ingestion_services.policy_is_valid(source.policy),
        "can_run": ingestion_services.can_run(source),
        "moves": ingestion_services.STAFF_MOVES.get(source.status, []),
        "mappings": ingestion.category_mappings(source),
        "schedules": ingestion.schedules(source),
        "categories": catalog.console_categories(),
        "runs": ingestion.runs(source.public_id)[:10],
        "open_dead_letters": ingestion.dead_letters(DeadLetterStatus.OPEN, source.public_id).count(),
        "snapshots": ingestion.snapshots(source),
        "connector": next((item for item in connector_registry() if item["key"] == source.adapter), None),
        "readiness": ingestion_services.source_readiness(source),
    }
    return render(request, "control/pages/sources/source_detail.html", context)


def _back(source):
    return redirect("control:source_detail", public_id=source.public_id)


@staff_required("ingestion.change_merchantsource")
@require_POST
def source_move(request, public_id):
    source = _source_or_404(public_id)
    try:
        ingestion_services.move_source(
            source=source, to=request.POST.get("to", ""), reason=request.POST.get("reason", ""),
            actor=request.user, request=request,
        )  # fmt: skip
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.saved")
    return _back(source)


@staff_required("ingestion.change_merchantsource")
@require_POST
def source_run(request, public_id):
    source = _source_or_404(public_id)
    try:
        ingestion_services.request_run(source=source, actor=request.user, request=request)
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.run_requested")
    return _back(source)


@staff_required("ingestion.takedown_merchantsource")
@require_POST
def source_takedown(request, public_id):
    """docs/07 F10 (Partner Manager / Super Admin + re-auth): final; a task archives all the source's products."""
    source = _source_or_404(public_id)
    if response := reauth_response(request):
        return response
    try:
        ingestion_services.take_down_source(
            source=source, reason=request.POST.get("reason", ""), evidence=request.POST.get("evidence", ""),
            actor=request.user, request=request,
        )  # fmt: skip
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.taken_down")
    return _back(source)


@staff_required("ingestion.change_merchantsource")
@require_POST
def source_rollback(request, public_id, run_id):
    """ADR-028: back to the catalog state after an earlier good run (the source is paused afterwards)."""
    source = _source_or_404(public_id)
    snapshot = ingestion.snapshot(source, run_id)
    if snapshot is None:
        raise Http404
    try:
        ingestion_services.rollback_to_snapshot(source=source, snapshot=snapshot, actor=request.user, request=request)
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.rolled_back")
    return _back(source)


@staff_required("ingestion.change_sourcepolicy")
@require_POST
def policy_save(request, public_id):
    source = _source_or_404(public_id)
    form = PolicyForm(request.POST)
    try:
        if not form.is_valid():
            raise DomainError("VALIDATION_ERROR")
        ingestion_services.save_policy(source=source, facts=form.cleaned_data, actor=request.user, request=request)
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.policy_saved")
    return _back(source)


@staff_required("ingestion.approve_sourcepolicy")
@require_POST
def policy_approve(request, public_id):
    source = _source_or_404(public_id)
    if response := reauth_response(request):
        return response
    expires = request.POST.get("expires_at", "")
    try:
        expires_at = (
            timezone.make_aware(datetime.combine(datetime.strptime(expires, "%Y-%m-%d").date(), time.max))
            if expires
            else None
        )
        ingestion_services.approve_policy(source=source, expires_at=expires_at, actor=request.user, request=request)
    except ValueError:
        _say(request, messages.ERROR, "control.sources.error.invalid")
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.policy_approved")
    return _back(source)


@staff_required("ingestion.change_categorymapping")
@require_POST
def mapping_save(request, public_id):
    source = _source_or_404(public_id)
    try:
        ingestion_services.save_category_mapping(
            source=source, source_category=request.POST.get("source_category", ""),
            category=catalog.category(request.POST.get("category", "")), actor=request.user, request=request,
        )  # fmt: skip
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.saved")
    return _back(source)


@staff_required("ingestion.change_categorymapping")
@require_POST
def mapping_delete(request, public_id, mapping_id):
    source = _source_or_404(public_id)
    mapping = ingestion.category_mapping(source, mapping_id)
    if mapping is None:
        raise Http404
    ingestion_services.delete_category_mapping(mapping=mapping, actor=request.user, request=request)
    _say(request, messages.SUCCESS, "control.sources.saved")
    return _back(source)


# --- Source health (P3-T12)


@staff_required("ingestion.view_importrun")
def health(request):
    choice = request.GET.get("days", "")
    days = int(choice) if choice in {str(window) for window in ingestion.HEALTH_WINDOWS} else 7
    context = {"rows": ingestion.source_health(days=days), "days": days, "windows": ingestion.HEALTH_WINDOWS}
    return render(request, "control/pages/sources/health.html", context)


# --- Catalog alerts (ADR-028)


@staff_required("ingestion.view_catalogalert")
def alerts(request):
    open_only = request.GET.get("show") != "all"
    page = Paginator(ingestion.alerts(open_only=open_only, source_public_id=request.GET.get("source", "")), 50)
    context = {"alerts": page.get_page(request.GET.get("page")), "open_only": open_only}
    return render(request, "control/pages/sources/alerts.html", context)


@staff_required("ingestion.change_catalogalert")
@require_POST
def alert_acknowledge(request, pk):
    alert = ingestion.alert(pk)
    if alert is None:
        raise Http404
    ingestion_services.acknowledge_alert(alert=alert, actor=request.user, request=request)
    _say(request, messages.SUCCESS, "control.alerts.acknowledged")
    return redirect("control:alerts")


# --- Import runs and the dead-letter queue


@staff_required("ingestion.view_importrun")
def runs(request):
    source, status = request.GET.get("source", ""), request.GET.get("status", "")
    page = Paginator(ingestion.runs(source, status), 50).get_page(request.GET.get("page"))
    context = {"runs": page, "source": source, "status": status, "statuses": RunStatus.values}
    return render(request, "control/pages/sources/runs.html", context)


@staff_required("ingestion.view_importrun")
def run_detail(request, public_id):
    run = ingestion.run(public_id)
    if run is None:
        raise Http404
    context = {"run": run, "dead_letters": run.dead_letters.order_by("-created_at")[:100]}
    return render(request, "control/pages/sources/run_detail.html", context)


@staff_required("ingestion.view_deadletterrecord")
def dead_letters(request):
    status = request.GET.get("status", DeadLetterStatus.OPEN)
    status = status if status in DeadLetterStatus.values else DeadLetterStatus.OPEN
    page = Paginator(ingestion.dead_letters(status, request.GET.get("source", "")), 50).get_page(
        request.GET.get("page")
    )
    context = {"records": page, "status": status, "statuses": DeadLetterStatus.values}
    return render(request, "control/pages/sources/dead_letters.html", context)


@staff_required("ingestion.change_deadletterrecord")
@require_POST
def dead_letter_close(request, public_id):
    record = ingestion.dead_letter(public_id)
    if record is None:
        raise Http404
    try:
        ingestion_services.close_dead_letter(
            record=record, status=request.POST.get("status", ""), actor=request.user, request=request
        )
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.sources.saved")
    return redirect("control:dead_letters")
