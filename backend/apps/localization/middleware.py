from dataclasses import replace

from django.http import Http404, HttpResponseRedirect
from django.utils import translation

from apps.core.api.exceptions import json_error_response

from . import selectors
from .selectors import InvalidLocaleParam, resolve

# Paths outside the language-prefixed website (ADR-026): their language comes from preferences only.
# /accounts/ too: OAuth callback URLs registered with providers and links in emails must not vary by language.
UNPREFIXED_PATHS = ("/api/", "/control/", "/static/", "/media/", "/metrics", "/locale/", "/accounts/")


class LocalizationMiddleware:
    """Resolves request.locale (language, display currency, viewer country) and activates Django's i18n.

    Website pages: the URL decides the language — default language unprefixed, others under `/<code>/`;
    a disabled prefix is a 404, and an unprefixed GET from a viewer who prefers another enabled language
    is redirected to that language's URL.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            locale = resolve(request)
        except InvalidLocaleParam as exc:
            request.locale = None
            return json_error_response(request, "VALIDATION_ERROR", fields=exc.fields)

        if not request.path_info.startswith(UNPREFIXED_PATHS):
            default_language = selectors.defaults()[0]
            prefix = translation.get_language_from_path(request.path_info)
            if prefix and prefix not in selectors.languages():
                raise Http404
            if prefix is None and locale.language.code != default_language and request.method in ("GET", "HEAD"):
                return HttpResponseRedirect(f"/{locale.language.code}{request.get_full_path()}")
            locale = replace(locale, language=selectors.languages()[prefix or default_language])

        request.locale = locale
        code = locale.language.code
        translation.activate(code)
        request.LANGUAGE_CODE = code
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", code)
        translation.deactivate()
        return response
