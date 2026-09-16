"""Stable API problem envelope; never expose exception internals in 5xx responses."""
from django.http import JsonResponse
from rest_framework.exceptions import APIException
from rest_framework.views import exception_handler as drf_exception_handler

MESSAGES = {
    400: ("invalid_request", "The request could not be processed."),
    401: ("authentication_required", "Authentication is required."),
    403: ("permission_denied", "You do not have permission to perform this action."),
    404: ("not_found", "The requested resource was not found."),
    405: ("method_not_allowed", "This method is not allowed."),
    406: ("not_acceptable", "The requested response format is unavailable."),
    409: ("conflict", "The request conflicts with the current resource state."),
    415: ("unsupported_media_type", "The request media type is not supported."),
    429: ("rate_limited", "Too many requests. Try again later."),
    500: ("internal_error", "An unexpected error occurred."),
    503: ("service_unavailable", "The service is temporarily unavailable."),
}


class ServiceUnavailable(APIException):
    status_code = 503
    default_code = "service_unavailable"
    default_detail = "The service is temporarily unavailable."


def problem(status, request, field_errors=None):
    code, message = MESSAGES.get(status, ("request_failed", "The request failed."))
    return {
        "type": "about:blank", "status": status, "code": code, "message": message,
        "field_errors": field_errors or {},
        "trace_id": getattr(request, "request_id", ""),
        "retryable": status in {429, 502, 503, 504},
    }


def exception_handler(exc, context):
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    fields = {}
    if response.status_code == 400:
        data = response.data
        fields = data if isinstance(data, dict) and "detail" not in data else {"non_field_errors": data}
    response.data = problem(response.status_code, context.get("request"), fields)
    response.content_type = "application/problem+json"
    response["Cache-Control"] = "no-store"
    return response


def django_problem(request, status):
    response = JsonResponse(problem(status, request), status=status, content_type="application/problem+json")
    response["Cache-Control"] = "no-store"
    return response
