from django.http import Http404
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from django.views.generic import TemplateView

from apps.content import selectors as content_selectors
from apps.localization import selectors as l10n
from apps.localization.urls import localized_path

COOKIE_MAX_AGE = 365 * 24 * 3600


class HomeView(TemplateView):
    template_name = "storefront/pages/home.html"


@require_POST
def set_locale(request):
    """Header switchers: remember language/currency/country choices (enabled values only) and go back."""
    next_url = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure()):
        next_url = "/"
    language = request.POST.get("lang", "").lower()
    currency = request.POST.get("currency", "").upper()
    country = request.POST.get("country", "").upper()
    target_language = language if language in l10n.languages() else request.locale.language.code
    response = redirect(localized_path(next_url, target_language))
    choices = {
        "ta_lang": language if language in l10n.languages() else None,
        "ta_currency": currency if currency in l10n.currencies() and l10n.currencies()[currency].enabled else None,
        "ta_country": country if country in l10n.countries() else None,
    }
    for cookie, value in choices.items():
        if value:
            response.set_cookie(
                cookie, value, max_age=COOKIE_MAX_AGE, samesite="Lax", secure=request.is_secure(), httponly=True
            )
    return response


def content_page(request, slug):
    """/<lang>/pages/<slug>/ — a published ContentPage in the page language (fallback: source text)."""
    page = content_selectors.published_page(slug, request.locale.language.code)
    if page is None:
        raise Http404
    return render(request, "storefront/pages/content.html", {"page": page})


def page_not_found(request, exception=None):
    return render(request, "errors/404.html", status=404)


def permission_denied(request, exception=None):
    return render(request, "errors/403.html", status=403)


def too_many_requests(request, exception=None):
    return render(request, "errors/429.html", status=429)


def server_error(request):
    return render(request, "errors/500.html", status=500)
