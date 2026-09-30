import logging
import re
import secrets

from .api.exceptions import json_error_response

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,128}$")
_STATUS_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 403: "PERMISSION_DENIED"}


class RequestIDMiddleware:
    """Accept a safe X-Request-ID or generate one; echo it; API responses get X-API-Version (docs/05 §1.1).

    Django-level errors on /api/ paths (unrouted 404, CSRF 403, unhandled 500) are turned into the error envelope.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        incoming = request.headers.get("X-Request-ID", "")
        request.request_id = incoming if REQUEST_ID_RE.fullmatch(incoming) else secrets.token_hex(16)
        response = self.get_response(request)
        is_api = request.path.startswith("/api/")
        if is_api and response.status_code >= 400 and not getattr(response, "is_error_envelope", False):
            code = _STATUS_CODES.get(response.status_code, "INTERNAL_ERROR" if response.status_code >= 500 else None)
            if code:
                response = json_error_response(request, code)
        response["X-Request-ID"] = request.request_id
        if is_api:
            response["X-API-Version"] = "1"
        return response

    def process_exception(self, request, exception):
        if request.path.startswith("/api/"):
            logging.getLogger("django.request").error("unhandled_api_exception", exc_info=exception)
            return json_error_response(request, "INTERNAL_ERROR")
        return None
