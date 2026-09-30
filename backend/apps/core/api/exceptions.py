"""The one error envelope for every non-2xx API response (docs/05 §1.3)."""

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404, JsonResponse
from rest_framework import exceptions as drf
from rest_framework.response import Response

from ..exceptions import ERROR_CODES, RETRYABLE_CODES, DomainError

# ponytail: English defaults until P1-T13; they become the source text of translation keys `errors.<code>`.
MESSAGES = {
    "VALIDATION_ERROR": "Some fields are invalid.",
    "INVALID_STATE_TRANSITION": "This action is not allowed in the current state.",
    "NOT_AUTHENTICATED": "Please sign in to continue.",
    "PERMISSION_DENIED": "You do not have permission to do this.",
    "NOT_FOUND": "Not found.",
    "METHOD_NOT_ALLOWED": "This method is not allowed.",
    "NOT_ACCEPTABLE": "The requested response format is not available.",
    "IDEMPOTENCY_KEY_REUSED": "This request key was already used with different data.",
    "UNSUPPORTED_MEDIA_TYPE": "This request body type is not supported.",
    "RATE_LIMITED": "Too many requests. Please try again later.",
    "INTERNAL_ERROR": "Something went wrong. Please try again.",
    "SERVICE_UNAVAILABLE": "The service is temporarily unavailable.",
}

_DRF_CODES = [
    (drf.ValidationError, "VALIDATION_ERROR"),
    (drf.ParseError, "VALIDATION_ERROR"),
    (drf.NotAuthenticated, "NOT_AUTHENTICATED"),
    (drf.AuthenticationFailed, "NOT_AUTHENTICATED"),
    (drf.PermissionDenied, "PERMISSION_DENIED"),
    (drf.NotFound, "NOT_FOUND"),
    (drf.MethodNotAllowed, "METHOD_NOT_ALLOWED"),
    (drf.NotAcceptable, "NOT_ACCEPTABLE"),
    (drf.UnsupportedMediaType, "UNSUPPORTED_MEDIA_TYPE"),
    (drf.Throttled, "RATE_LIMITED"),
]


def error_body(request, code: str, *, fields: dict | None = None, details: dict | None = None) -> dict:
    return {
        "error": {
            "code": code,
            "message": MESSAGES.get(code, code.replace("_", " ").capitalize() + "."),
            "fields": fields or {},
            "retryable": code in RETRYABLE_CODES,
            "trace_id": getattr(request, "trace_id", "") or getattr(request, "request_id", ""),
            "details": details or {},
        }
    }


def _mark(response):
    response["Cache-Control"] = "no-store"
    response.is_error_envelope = True
    return response


def error_response(request, code: str, *, fields=None, details=None) -> Response:
    return _mark(Response(error_body(request, code, fields=fields, details=details), status=ERROR_CODES[code]))


def json_error_response(request, code: str) -> JsonResponse:
    """For responses produced outside DRF (Django 404/500 on /api/ paths)."""
    return _mark(JsonResponse(error_body(request, code), status=ERROR_CODES[code]))


def handler(exc, context):
    request = context.get("request")
    if isinstance(exc, DomainError):
        return error_response(request, exc.code, fields=exc.fields, details=exc.details)
    if isinstance(exc, Http404):
        return error_response(request, "NOT_FOUND")
    if isinstance(exc, DjangoPermissionDenied):
        return error_response(request, "PERMISSION_DENIED")
    if isinstance(exc, drf.APIException):
        code = next((c for cls, c in _DRF_CODES if isinstance(exc, cls)), None)
        if code is None:
            return None  # unknown API exception → Django 500 → INTERNAL_ERROR via middleware
        fields, details = {}, {}
        if isinstance(exc, drf.ValidationError):
            fields = exc.detail if isinstance(exc.detail, dict) else {"non_field_errors": exc.detail}
        if isinstance(exc, drf.Throttled) and exc.wait is not None:
            details = {"retry_after": int(exc.wait)}
        response = error_response(request, code, fields=fields, details=details)
        if getattr(exc, "wait", None):
            response["Retry-After"] = str(int(exc.wait))
        return response
    return None
