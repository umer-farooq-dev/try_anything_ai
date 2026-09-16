from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db.models import Count
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from src.configuration.audit import AuditEvent
from src.configuration.models import Currency, Language, SiteConfiguration, Translation
from src.core.health import readiness

SECTIONS = {
    "overview": ("Dashboard", "control/rizz/pages/index.html"),
    "languages": ("Languages", "control/rizz/pages/languages.html"),
    "currencies": ("Currencies", "control/rizz/pages/currencies.html"),
    "status": ("System Status", "control/rizz/pages/status.html"),
    "activity": ("Activity Log", "control/rizz/pages/activity.html"),
}


@never_cache
@login_required
@require_GET
def dashboard(request, section="overview"):
    if section not in SECTIONS:
        raise Http404
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm("configuration.view_siteconfiguration"):
        raise PermissionDenied
    can_view_audit = request.user.has_perm("configuration.view_auditevent")
    if section == "activity" and not can_view_audit:
        raise PermissionDenied
    AuditEvent.objects.create(
        actor_id_snapshot=str(request.user.pk), action=f"control.{section}.viewed",
        target="site_configuration", trace_id=getattr(request, "request_id", ""),
    )
    title, template = SECTIONS[section]
    context = {
        "site_configuration": SiteConfiguration.objects.select_related("default_language", "default_currency").first(),
        "environment": settings.ENVIRONMENT,
        "section": section,
        "page_title": title,
        "can_view_audit": can_view_audit,
    }
    if section == "overview":
        context.update(
            language_count=Language.objects.filter(enabled=True).count(),
            currency_count=Currency.objects.filter(enabled=True).count(),
            translation_count=Translation.objects.count(),
        )
    elif section == "languages":
        context["languages"] = Language.objects.annotate(translation_count=Count("translation"))
    elif section == "currencies":
        context["currencies"] = Currency.objects.all()
    elif section == "status":
        labels = {"database": "Database", "cache": "Cache", "broker": "Task broker", "storage": "Media storage"}
        context["checks"] = [{"name": labels[key], "status": value} for key, value in readiness().items()]
        context["checked_at"] = timezone.now()
    elif section == "activity":
        context["events"] = Paginator(AuditEvent.objects.all(), 25).get_page(request.GET.get("page"))
    return render(request, template, context)


@login_required
def legacy_dashboard(request):
    return redirect("website:control")
