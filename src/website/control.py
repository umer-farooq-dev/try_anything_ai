import csv
import io
import json

from allauth.account.decorators import reauthentication_required
from allauth.account.internal.flows.reauthentication import did_recently_authenticate
from allauth.account.models import EmailAddress
from allauth.core.exceptions import ReauthenticationRequired
from allauth.socialaccount.models import SocialAccount
from allauth.usersessions.models import UserSession
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from src.catalog.adapters import ManualJSONAdapter
from src.catalog.forms import MerchantSourceForm
from src.catalog.models import (
    AssetVersion,
    Brand,
    Category,
    ImportRun,
    MerchantSource,
    Product,
    SourceProductRecord,
    TryOnAsset,
)
from src.catalog.services import ingest_normalized_records
from src.configuration.audit import AuditEvent
from src.configuration.forms import (
    CurrencyForm,
    CurrencyRateForm,
    LanguageForm,
    SiteConfigurationForm,
    TranslationForm,
    TranslationKeyForm,
)
from src.configuration.models import Currency, CurrencyRate, Language, SiteConfiguration, Translation, TranslationKey
from src.configuration.services import invalidate_translation_cache
from src.core.health import readiness

SECTIONS = {
    "overview": ("Dashboard", "control/rizz/pages/index.html"),
    "languages": ("Languages", "control/rizz/pages/languages.html"),
    "currencies": ("Currencies", "control/rizz/pages/currencies.html"),
    "translations": ("Translations", "control/rizz/pages/translations.html"),
    "rates": ("Exchange Rates", "control/rizz/pages/rates.html"),
    "users": ("Users & Privacy", "control/rizz/pages/users.html"),
    "sources": ("Catalog Sources", "control/rizz/pages/sources.html"),
    "catalog": ("Products & Taxonomy", "control/rizz/pages/catalog.html"),
    "assets": ("Try-on Assets", "control/rizz/pages/assets.html"),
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
        "users": "accounts.view_user",
        "sources": "catalog.view_merchantsource",
        "catalog": "catalog.view_product",
        "assets": "catalog.view_tryonasset",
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
        context["translation_keys"] = TranslationKey.objects.all()
        total_keys = TranslationKey.objects.count()
        context["coverage"] = [{
            "language": language,
            "published": Translation.objects.filter(language=language, status=Translation.Status.PUBLISHED).count(),
            "total": total_keys,
        } for language in Language.objects.filter(enabled=True)]
        preview_code = request.GET.get("preview_language")
        preview_language = Language.objects.filter(code=preview_code, enabled=True).first()
        if preview_language:
            context["preview_language"] = preview_language
            published = dict(Translation.objects.filter(
                language=preview_language, status=Translation.Status.PUBLISHED,
            ).values_list("key", "value"))
            english = dict(Translation.objects.filter(
                language__code="en", status=Translation.Status.PUBLISHED,
            ).values_list("key", "value"))
            context["preview_rows"] = [{
                "key": item.full_key,
                "value": published.get(item.full_key) or english.get(item.full_key) or item.source_text,
                "fallback": item.full_key not in published,
            } for item in TranslationKey.objects.all()]
    elif section == "rates":
        context["rates"] = CurrencyRate.objects.select_related("base_currency", "quote_currency")
    elif section == "users":
        context["users"] = Paginator(get_user_model().objects.all().order_by("-date_joined"), 25).get_page(
            request.GET.get("page")
        )
        selected_id = request.GET.get("user")
        if selected_id:
            selected = get_object_or_404(get_user_model(), pk=selected_id)
            context.update(
                selected_user=selected,
                verified_emails=EmailAddress.objects.filter(user=selected, verified=True),
                social_identities=SocialAccount.objects.filter(user=selected),
                consent_records=selected.consent_records.all(),
                deletion_requests=selected.deletion_requests.all(),
                user_sessions=UserSession.objects.filter(user=selected).order_by("-last_seen_at"),
            )
    elif section == "sources":
        context.update(
            sources=MerchantSource.objects.prefetch_related("import_runs").all(),
            import_runs=ImportRun.objects.select_related("source").all()[:25],
            dead_letters=SourceProductRecord.objects.filter(
                review_status=SourceProductRecord.ReviewStatus.DEAD_LETTER,
            ).select_related("source", "import_run")[:25],
        )
    elif section == "catalog":
        context.update(
            brands=Brand.objects.all(),
            categories=Category.objects.select_related("parent").all(),
            products=Paginator(Product.objects.select_related("brand", "category", "primary_source"), 25).get_page(
                request.GET.get("page"),
            ),
        )
    elif section == "assets":
        context.update(
            assets=TryOnAsset.objects.select_related("product", "variant").prefetch_related("versions").all(),
            asset_versions=AssetVersion.objects.select_related("asset", "asset__product").all()[:50],
        )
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


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def merchant_source_editor(request, pk=None):
    permission = "catalog.change_merchantsource" if pk else "catalog.add_merchantsource"
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm(permission):
        raise PermissionDenied
    source = get_object_or_404(MerchantSource, pk=pk) if pk else None
    form = MerchantSourceForm(request.POST or None, instance=source)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        AuditEvent.objects.create(
            actor_id_snapshot=str(request.user.pk),
            action=f"catalog.source.{'updated' if source else 'created'}",
            target=f"source:{saved.pk}",
            trace_id=getattr(request, "request_id", ""),
        )
        messages.success(request, "Catalog source saved.")
        return redirect("website:control-sources")
    return render(request, "control/rizz/pages/editor.html", {
        "form": form,
        "object": source,
        "kind": "catalog source",
        "page_title": f"{'Edit' if source else 'Add'} catalog source",
        "section": "sources",
        "return_url": "website:control-sources",
    })


@never_cache
@login_required
@require_http_methods(["GET", "POST"])
def import_catalog_source(request, pk):
    source = get_object_or_404(MerchantSource, pk=pk)
    if not request.user.is_active or not request.user.is_staff or not request.user.has_perm("catalog.manage_source"):
        raise PermissionDenied
    if request.method == "POST":
        upload = request.FILES.get("file")
        if upload is None or upload.size > settings.CATALOG_IMPORT_MAX_BYTES:
            messages.error(request, "Choose a JSON feed within the configured import size limit.")
        else:
            try:
                records = ManualJSONAdapter.parse(json.loads(upload.read().decode("utf-8")))
                result = ingest_normalized_records(source.pk, records, actor_id=str(request.user.pk))
                messages.success(request, f"Import complete: {result.created} created, {result.updated} updated, {result.rejected} reviewed.")
            except (UnicodeDecodeError, ValueError, ValidationError) as exc:
                messages.error(request, f"Import failed: {exc}")
        return redirect("website:control-sources")
    return render(request, "control/rizz/pages/import-source.html", {"source": source, "section": "sources"})


EDITORS = {
    "language": (Language, LanguageForm, "configuration.change_language", "website:control-languages"),
    "currency": (Currency, CurrencyForm, "configuration.change_currency", "website:control-currencies"),
    "translation": (Translation, TranslationForm, "configuration.change_translation", "website:control-translations"),
    "translation-key": (
        TranslationKey, TranslationKeyForm, "configuration.change_translationkey", "website:control-translations",
    ),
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
    if kind == "rate" and request.method == "POST" and not did_recently_authenticate(request):
        raise ReauthenticationRequired()
    form = form_class(request.POST or None, instance=instance)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            saved = form.save(commit=False)
            if isinstance(saved, CurrencyRate):
                saved.updated_by = request.user
            if isinstance(saved, Translation) and instance and form.has_changed():
                current_version = Translation.objects.select_for_update().only("version").get(pk=instance.pk).version
                saved.version = current_version + 1
            saved.save()
            if isinstance(saved, (Translation, TranslationKey)):
                invalidate_translation_cache()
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
        "section": {
            "language": "languages", "currency": "currencies", "translation": "translations",
            "translation-key": "translations", "rate": "rates",
        }[kind],
        "return_url": return_url,
    })


@never_cache
@login_required
@reauthentication_required(allow_get=True)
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


@never_cache
@login_required
@require_GET
def export_translations(request):
    if not request.user.is_staff or not request.user.has_perm("configuration.view_translation"):
        raise PermissionDenied
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = 'attachment; filename="translations.csv"'
    writer = csv.writer(response)
    writer.writerow(["language", "namespace", "key", "value", "status", "version"])
    for item in Translation.objects.select_related("language", "translation_key").order_by("language__code", "key"):
        namespace = item.translation_key.namespace if item.translation_key else "general"
        short_key = item.translation_key.key if item.translation_key else item.key
        writer.writerow([item.language.code, namespace, short_key, item.value, item.status, item.version])
    return response


@never_cache
@login_required
@require_POST
def import_translations(request):
    if not request.user.is_staff or not (
        request.user.has_perm("configuration.add_translation")
        and request.user.has_perm("configuration.change_translation")
    ):
        raise PermissionDenied
    upload = request.FILES.get("file")
    if upload is None or upload.size > 1024 * 1024:
        messages.error(request, "Choose a UTF-8 CSV file no larger than 1 MB.")
        return redirect("website:control-translations")
    try:
        rows = list(csv.DictReader(io.StringIO(upload.read().decode("utf-8-sig"))))
        required = {"language", "namespace", "key", "value", "status"}
        if not rows or not required.issubset(rows[0]):
            raise ValueError("CSV headers are incomplete.")
        with transaction.atomic():
            changed = 0
            for row in rows:
                language = Language.objects.get(code=row["language"], enabled=True)
                registry = TranslationKey.objects.get(namespace=row["namespace"], key=row["key"])
                item = Translation.objects.filter(language=language, key=registry.full_key).first()
                if item:
                    item.value = row["value"]
                    item.status = row["status"]
                    item.translation_key = registry
                    item.version += 1
                else:
                    item = Translation(
                        language=language, translation_key=registry, key=registry.full_key,
                        value=row["value"], status=row["status"],
                    )
                item.full_clean()
                item.save()
                changed += 1
            AuditEvent.objects.create(
                actor_id_snapshot=str(request.user.pk), action="configuration.translations.imported",
                target=f"translations:{changed}", trace_id=getattr(request, "request_id", ""),
            )
        invalidate_translation_cache()
        messages.success(request, f"Imported {changed} translation rows.")
    except (UnicodeDecodeError, ValueError, Language.DoesNotExist, TranslationKey.DoesNotExist, ValidationError) as exc:
        messages.error(request, f"Translation import failed: {exc}")
    return redirect("website:control-translations")


@never_cache
@login_required
@reauthentication_required()
@require_POST
def revoke_user_session(request, pk):
    if not request.user.is_staff or not request.user.has_perm("accounts.change_user"):
        raise PermissionDenied
    session = get_object_or_404(UserSession, pk=pk)
    target_user_id = session.user_id
    if session.session_key == request.session.session_key:
        messages.error(request, "Use your own session manager to end the current session.")
    else:
        session.end()
        AuditEvent.objects.create(
            actor_id_snapshot=str(request.user.pk), action="account.session.revoked",
            target=f"user:{target_user_id}", trace_id=getattr(request, "request_id", ""),
        )
        messages.success(request, "Session revoked.")
    return redirect(f"{reverse('website:control-users')}?user={target_user_id}")


@never_cache
@login_required
@reauthentication_required()
@require_POST
def change_user_status(request, pk):
    if not request.user.is_staff or not request.user.has_perm("accounts.change_user"):
        raise PermissionDenied
    target = get_object_or_404(get_user_model(), pk=pk)
    if target.pk == request.user.pk or target.is_superuser:
        raise PermissionDenied
    target.is_active = request.POST.get("is_active") == "true"
    target.save(update_fields=["is_active"])
    AuditEvent.objects.create(
        actor_id_snapshot=str(request.user.pk), action="account.status.updated",
        target=f"user:{target.pk}", trace_id=getattr(request, "request_id", ""),
    )
    messages.success(request, "User status updated.")
    return redirect(f"{reverse('website:control-users')}?user={target.pk}")
