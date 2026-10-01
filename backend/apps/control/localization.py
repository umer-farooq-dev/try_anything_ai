"""Control console → Localization (P2-T14): languages, translations, currencies, rates, countries, defaults.

Every write goes through localization.services (audited, cache-invalidating). Labels and errors are translation keys.
"""

from urllib.parse import quote

from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.core.exceptions import DomainError
from apps.localization import selectors as l10n
from apps.localization import services as l10n_services
from apps.localization.enums import Direction, MachineTranslator, SymbolPosition

from .access import reauth_required, staff_required
from .forms import (
    CountryForm,
    CurrencyForm,
    DefaultsForm,
    LanguageForm,
    MachineTranslationForm,
    RateForm,
    TranslationForm,
    TranslationImportForm,
)


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code, **params))


def _error_key(error: DomainError) -> str:
    codes = [code for values in error.fields.values() for code in values]
    return f"control.l10n.error.{codes[0]}" if codes else "control.l10n.error.invalid"


# --- Languages


@staff_required("localization.view_language")
def languages(request):
    context = {"languages": l10n.console_languages(), "default_code": l10n.defaults()[0]}
    return render(request, "control/pages/l10n/languages.html", context)


def _language_form(request, form, language=None, error=None):
    context = {"form": form, "language": language, "directions": Direction.values, "error": error}
    return render(request, "control/pages/l10n/language_form.html", context)


@staff_required("localization.add_language")
def language_new(request):
    form = LanguageForm(request.POST or None)
    if request.method == "POST":
        if not form.is_valid():
            return _language_form(request, form, error="control.l10n.error.invalid")
        try:
            l10n_services.save_language(**form.cleaned_data, actor=request.user)
        except DomainError as error:
            return _language_form(request, form, error=_error_key(error))
        _say(request, messages.SUCCESS, "control.l10n.saved")
        return redirect("control:l10n_languages")
    return _language_form(request, form)


@staff_required("localization.change_language")
def language_edit(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    if request.method == "POST":
        data = request.POST.copy()
        data["code"] = language.code
        form = LanguageForm(data)
        if not form.is_valid():
            return _language_form(request, form, language, error="control.l10n.error.invalid")
        try:
            l10n_services.save_language(**form.cleaned_data, language=language, actor=request.user)
        except DomainError as error:
            return _language_form(request, form, language, error=_error_key(error))
        _say(request, messages.SUCCESS, "control.l10n.saved")
        return redirect("control:l10n_languages")
    initial = {"code": language.code, "name": language.name, "native_name": language.native_name}
    return _language_form(request, LanguageForm(initial=initial | {"direction": language.direction}), language)


@staff_required("localization.change_language")
@require_POST
def language_toggle(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    try:
        l10n_services.set_enabled(obj=language, enabled=bool(request.POST.get("enabled")), actor=request.user)
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.l10n.saved")
    return redirect("control:l10n_languages")


# --- Translations


@staff_required("localization.view_translation")
def translations_home(request):
    default_language = l10n.defaults()[0]
    others = [lang.code for lang in l10n.console_languages() if lang.code != default_language]
    return redirect("control:l10n_translations", code=others[0] if others else default_language)


@staff_required("localization.view_translation")
def translations(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    state = request.GET.get("state", "all")
    if state not in l10n.TRANSLATION_FILTERS:
        state = "all"
    search = request.GET.get("q", "")
    if request.method == "POST":
        if not request.user.has_perm("localization.change_translation"):
            raise PermissionDenied
        form = TranslationForm(request.POST)
        key = l10n.translation_key(form.data.get("key_id") or 0) if form.is_valid() else None
        if key is None:
            _say(request, messages.ERROR, "control.l10n.error.invalid")
        else:
            row = l10n_services.save_translation(
                translation_key=key, language=language, value=form.cleaned_data["value"], actor=request.user
            )
            if request.POST.get("publish"):
                try:
                    l10n_services.publish_translation(translation=row, actor=request.user)
                except DomainError as error:
                    _say(request, messages.ERROR, _error_key(error), placeholders=", ".join(key.placeholders))
                else:
                    _say(request, messages.SUCCESS, "control.l10n.published_one")
            else:
                _say(request, messages.SUCCESS, "control.l10n.draft_saved")
        return redirect(request.get_full_path())
    page = Paginator(l10n.console_translations(language, state=state, search=search), 50).get_page(
        request.GET.get("page")
    )
    context = {
        "language": language,
        "languages": l10n.console_languages(),
        "rows": page,
        "state": state,
        "states": l10n.TRANSLATION_FILTERS,
        "search": search,
        "can_edit": request.user.has_perm("localization.change_translation"),
    }
    return render(request, "control/pages/l10n/translations.html", context)


@staff_required("localization.change_translation")
@require_POST
def translations_publish_all(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    published, skipped = l10n_services.publish_drafts(language=language, actor=request.user)
    _say(request, messages.SUCCESS, "control.l10n.published_all", published=published, skipped=skipped)
    return redirect("control:l10n_translations", code=code)


@staff_required("localization.view_translation")
def translations_export(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    response = HttpResponse(l10n_services.export_translations_csv(language=language), content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="translations-{language.code}.csv"'
    return response


@staff_required("localization.change_translation")
@require_POST
def translations_import(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    form = TranslationImportForm(request.POST, request.FILES)
    if not form.is_valid():
        _say(request, messages.ERROR, "control.l10n.error.invalid_csv")
        return redirect("control:l10n_translations", code=code)
    try:
        text = form.cleaned_data["file"].read().decode("utf-8-sig")
        counts = l10n_services.import_translations_csv(language=language, text=text, actor=request.user)
    except (UnicodeDecodeError, DomainError):
        _say(request, messages.ERROR, "control.l10n.error.invalid_csv")
    else:
        _say(request, messages.SUCCESS, "control.l10n.imported", **counts)
    return redirect("control:l10n_translations", code=code)


# --- Machine translation (F11, ADR-026; provider set in System settings, OQ-11)


@staff_required("localization.change_machinetranslationconfig")
@reauth_required
def machine_translation(request):
    error = None
    if request.method == "POST":
        form = MachineTranslationForm(request.POST)
        try:
            if not form.is_valid():
                raise DomainError("VALIDATION_ERROR")
            l10n_services.save_machine_translation_config(**form.cleaned_data, actor=request.user, request=request)
        except DomainError as exc:
            error = f"control.mt.error.{exc.fields['api_key'][0]}" if "api_key" in exc.fields else "control.mt.invalid"
        else:
            _say(request, messages.SUCCESS, "control.mt.saved")
            return redirect("control:machine_translation")
    context = {**l10n.machine_translation_settings(), "error": error, "providers": MachineTranslator.values}
    return render(request, "control/pages/machine_translation.html", context)


_REVIEW_LINKS = {  # translatable owner type → its editor in the console
    "ui": lambda ident, code: (
        reverse("control:l10n_translations", args=[code]) + "?q=" + quote(ident.partition(".")[2])
    ),
    "page": lambda ident, code: reverse("control:content_page_edit", args=[ident]) + f"?lang={code}",
    "email": lambda ident, code: reverse("control:content_email_edit", args=[ident]) + f"?lang={code}",
    "brand": lambda ident, code: reverse("control:catalog_brand_edit", args=[ident]) + f"?lang={code}",
    "category": lambda ident, code: reverse("control:catalog_category_edit", args=[ident]) + f"?lang={code}",
    "product": lambda ident, code: reverse("control:catalog_product", args=[ident]) + f"?lang={code}",
}


@staff_required("localization.view_translation")
def review(request, code=None):
    default_language = l10n.defaults()[0]
    languages = [lang for lang in l10n.console_languages() if lang.code != default_language]
    language = next((lang for lang in languages if lang.code == code), languages[0] if languages else None)
    queue = l10n.review_queue(language) if language else {"items": [], "missing": {}}
    page = Paginator(queue["items"], 50).get_page(request.GET.get("page"))
    for item in page:
        link = _REVIEW_LINKS.get(item["type"])
        item["url"] = link(item["ident"], language.code) if link and language else ""
    context = {
        "language": language,
        "languages": languages,
        "items": page,
        "missing": queue["missing"],
        "auto_translate": l10n.machine_translation_settings()["enabled"],
        "can_translate": request.user.has_perm("localization.add_translation"),
    }
    return render(request, "control/pages/l10n/review.html", context)


@staff_required("localization.add_translation")
@require_POST
def review_translate(request, code):
    language = get_object_or_404(l10n.console_language_queryset(), code=code)
    l10n_services.translate_missing(language=language, actor=request.user)
    _say(request, messages.SUCCESS, "control.mt.requested")
    return redirect("control:l10n_review_language", code=code)


# --- Currencies and rates


@staff_required("localization.view_currency")
def currencies(request):
    context = {"currencies": l10n.console_currencies(), "default_code": l10n.defaults()[1]}
    return render(request, "control/pages/l10n/currencies.html", context)


def _currency_form(request, form, currency=None, error=None):
    context = {"form": form, "currency": currency, "positions": SymbolPosition.values, "error": error}
    return render(request, "control/pages/l10n/currency_form.html", context)


@staff_required("localization.add_currency")
def currency_new(request):
    form = CurrencyForm(request.POST or None)
    if request.method == "POST":
        if not form.is_valid():
            return _currency_form(request, form, error="control.l10n.error.invalid")
        try:
            l10n_services.save_currency(**form.cleaned_data, actor=request.user)
        except DomainError as error:
            return _currency_form(request, form, error=_error_key(error))
        _say(request, messages.SUCCESS, "control.l10n.saved")
        return redirect("control:l10n_currencies")
    return _currency_form(request, form)


@staff_required("localization.change_currency")
def currency_edit(request, code):
    currency = get_object_or_404(l10n.console_currencies(), code=code)
    if request.method == "POST":
        data = request.POST.copy()
        data["code"] = currency.code
        form = CurrencyForm(data)
        if not form.is_valid():
            return _currency_form(request, form, currency, error="control.l10n.error.invalid")
        try:
            l10n_services.save_currency(**form.cleaned_data, currency=currency, actor=request.user)
        except DomainError as error:
            return _currency_form(request, form, currency, error=_error_key(error))
        _say(request, messages.SUCCESS, "control.l10n.saved")
        return redirect("control:l10n_currencies")
    initial = {
        "code": currency.code,
        "name": currency.name,
        "symbol": currency.symbol,
        "minor_units": currency.minor_units,
        "symbol_position": currency.symbol_position,
    }
    return _currency_form(request, CurrencyForm(initial=initial), currency)


@staff_required("localization.change_currency")
@require_POST
def currency_toggle(request, code):
    currency = get_object_or_404(l10n.console_currencies(), code=code)
    try:
        l10n_services.set_enabled(obj=currency, enabled=bool(request.POST.get("enabled")), actor=request.user)
    except DomainError as error:
        _say(request, messages.ERROR, _error_key(error))
    else:
        _say(request, messages.SUCCESS, "control.l10n.saved")
    return redirect("control:l10n_currencies")


@staff_required("localization.view_currencyrate")
def rates(request):
    if request.method == "POST":
        if not request.user.has_perm("localization.add_currencyrate"):
            raise PermissionDenied
        form = RateForm(request.POST)
        currencies_by_code = {c.code: c for c in l10n.console_currencies()}
        if not form.is_valid():
            _say(request, messages.ERROR, "control.l10n.error.invalid")
        else:
            data = form.cleaned_data
            base, quote = currencies_by_code.get(data["base"]), currencies_by_code.get(data["quote"])
            try:
                if base is None or quote is None:
                    raise DomainError("VALIDATION_ERROR", fields={"base": ["invalid"]})
                l10n_services.add_rate(
                    base=base,
                    quote=quote,
                    rate=data["rate"],
                    effective_at=data["effective_at"],
                    expires_at=data["expires_at"],
                    actor=request.user,
                )
            except DomainError as error:
                _say(request, messages.ERROR, _error_key(error))
            else:
                _say(request, messages.SUCCESS, "control.l10n.rate_added")
        return redirect("control:l10n_rates")
    page = Paginator(l10n.console_rates(), 25).get_page(request.GET.get("page"))
    context = {
        "rates": page,
        "currencies": l10n.console_currencies(),
        "can_add": request.user.has_perm("localization.add_currencyrate"),
    }
    return render(request, "control/pages/l10n/rates.html", context)


# --- Countries


@staff_required("localization.view_country")
def countries(request):
    search = request.GET.get("q", "")
    if request.method == "POST":
        if not request.user.has_perm("localization.change_country"):
            raise PermissionDenied
        country = get_object_or_404(l10n.console_countries(), code=request.POST.get("code", ""))
        form = CountryForm(request.POST)
        try:
            if not form.is_valid():
                raise DomainError("VALIDATION_ERROR")
            l10n_services.save_country(country=country, **form.cleaned_data, actor=request.user)
        except DomainError as error:
            _say(request, messages.ERROR, _error_key(error))
        else:
            _say(request, messages.SUCCESS, "control.l10n.saved")
        return redirect(request.get_full_path())
    page = Paginator(l10n.console_countries(search), 50).get_page(request.GET.get("page"))
    context = {
        "countries": page,
        "search": search,
        "languages": [lang for lang in l10n.console_languages() if lang.enabled],
        "currencies": [c for c in l10n.console_currencies() if c.enabled],
        "can_edit": request.user.has_perm("localization.change_country"),
    }
    return render(request, "control/pages/l10n/countries.html", context)


# --- Defaults (Super Admin + re-auth, docs/09 §3)


@staff_required("localization.change_localizationsettings")
@reauth_required
def defaults(request):
    if request.method == "POST":
        form = DefaultsForm(request.POST)
        language = currency = None
        if form.is_valid():
            language = l10n.console_language_queryset().filter(code=form.cleaned_data["language"]).first()
            currency = l10n.console_currencies().filter(code=form.cleaned_data["currency"]).first()
        try:
            if language is None or currency is None:
                raise DomainError("VALIDATION_ERROR", fields={"language": ["must_be_enabled"]})
            l10n_services.set_defaults(language=language, currency=currency, actor=request.user)
        except DomainError as error:
            _say(request, messages.ERROR, _error_key(error))
        else:
            _say(request, messages.SUCCESS, "control.l10n.saved")
        return redirect("control:l10n_defaults")
    context = {
        "settings": l10n.console_settings(),
        "languages": [lang for lang in l10n.console_languages() if lang.enabled],
        "currencies": [c for c in l10n.console_currencies() if c.enabled],
    }
    return render(request, "control/pages/l10n/defaults.html", context)
