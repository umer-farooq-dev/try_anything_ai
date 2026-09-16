from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods

from src.configuration.audit import AuditEvent
from src.configuration.forms import CurrencyForm, CurrencyRateForm, LanguageForm, SiteConfigurationForm, TranslationForm
from src.configuration.models import Currency, CurrencyRate, Language, SiteConfiguration, Translation
from src.core.health import readiness

SECTIONS = {
    "overview": ("Dashboard", "control/rizz/pages/index.html"),
    "languages": ("Languages", "control/rizz/pages/languages.html"),
    "currencies": ("Currencies", "control/rizz/pages/currencies.html"),
    "translations": ("Translations", "control/rizz/pages/translations.html"),
    "rates": ("Exchange Rates", "control/rizz/pages/rates.html"),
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
    section_permissions = {
        "languages": "configuration.view_language",
        "currencies": "configuration.view_currency",
        "translations": "configuration.view_translation",
        "rates": "configuration.view_currencyrate",
    }
    if section in section_permissions and not request.user.has_perm(section_permissions[section]):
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
    elif section == "translations":
        context["translations"] = Translation.objects.select_related("language").order_by("language__code", "key")
    elif section == "rates":
        context["rates"] = CurrencyRate.objects.select_related("base_currency", "quote_currency")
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


EDITORS = {
    "language": (Language, LanguageForm, "configuration.change_language", "website:control-languages"),
    "currency": (Currency, CurrencyForm, "configuration.change_currency", "website:control-currencies"),
    "translation": (Translation, TranslationForm, "configuration.change_translation", "website:control-translations"),
    "rate": (CurrencyRate, CurrencyRateForm, "configuration.change_currencyrate", "website:control-rates"),
}


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def configuration_editor(request, kind, pk=None):
    if kind not in EDITORS:
        raise Http404
    model, form_class, change_permission, return_url = EDITORS[kind]
    add_permission = f"configuration.add_{model._meta.model_name}"
    permission = change_permission if pk else add_permission
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm(permission):
        raise PermissionDenied
    instance = get_object_or_404(model, pk=pk) if pk else None
    form = form_class(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            saved = form.save(commit=False)
            if isinstance(saved, Translation) and instance and form.has_changed():
                current_version = Translation.objects.select_for_update().only("version").get(pk=instance.pk).version
                saved.version = current_version + 1
            saved.save()
            AuditEvent.objects.create(
                actor_id_snapshot=str(request.user.pk),
                action=f"configuration.{kind}.{'updated' if instance else 'created'}",
                target=f"{kind}:{saved.pk}",
                trace_id=getattr(request, "request_id", ""),
            )
        messages.success(request, f"{model._meta.verbose_name.title()} saved successfully.")
        return redirect(return_url)
    return render(request, "control/rizz/pages/editor.html", {
        "form": form,
        "object": instance,
        "kind": kind,
        "page_title": f"{'Edit' if instance else 'Add'} {model._meta.verbose_name.title()}",
        "section": {"language": "languages", "currency": "currencies", "translation": "translations", "rate": "rates"}[kind],
        "return_url": return_url,
    })


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def configuration_defaults(request):
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm("configuration.change_siteconfiguration"):
        raise PermissionDenied
    instance = get_object_or_404(SiteConfiguration, pk=1)
    form = SiteConfigurationForm(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            locked = SiteConfiguration.objects.select_for_update().get(pk=1)
            locked.default_language = form.cleaned_data["default_language"]
            locked.default_currency = form.cleaned_data["default_currency"]
            locked.save(update_fields=["default_language", "default_currency"])
            AuditEvent.objects.create(
                actor_id_snapshot=str(request.user.pk), action="configuration.defaults.updated",
                target="site_configuration:1", trace_id=getattr(request, "request_id", ""),
            )
        messages.success(request, "Default language and currency updated.")
        return redirect("website:control")
    return render(request, "control/rizz/pages/editor.html", {
        "form": form, "object": instance, "kind": "defaults", "page_title": "Website Defaults",
        "section": "overview", "return_url": "website:control",
    })
