from django.utils import translation

from apps.core.api.exceptions import json_error_response

from .selectors import InvalidLocaleParam, resolve


class LocalizationMiddleware:
    """Resolves request.locale (language, display currency, viewer country) and activates Django's i18n."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        try:
            request.locale = resolve(request)
        except InvalidLocaleParam as exc:
            request.locale = None
            return json_error_response(request, "VALIDATION_ERROR", fields=exc.fields)
        code = request.locale.language.code
        translation.activate(code)
        request.LANGUAGE_CODE = code
        response = self.get_response(request)
        response.headers.setdefault("Content-Language", code)
        translation.deactivate()
        return response
