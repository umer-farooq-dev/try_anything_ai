import re
import secrets
import time
from urllib.parse import urlsplit

import structlog
from django.conf import settings

from .api.exceptions import json_error_response
from .observability import current_trace_id
from .subjects import get_subject

REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{8,128}$")
_STATUS_CODES = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 403: "PERMISSION_DENIED"}
logger = structlog.get_logger("http")


class RequestIDMiddleware:
    """Request/trace IDs, one structured log line per request, and error envelopes on /api/ (docs/05 §1.1).

    Accepts a safe X-Request-ID or generates one and echoes it. The trace ID is the OpenTelemetry trace when
    tracing is on, otherwise the request ID. Django's HTML error pages on /api/ paths (unrouted 404, CSRF 403,
    unhandled 500) are turned into the error envelope; JSON responses such as readiness 503 pass through.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        incoming = request.headers.get("X-Request-ID", "")
        request.request_id = incoming if REQUEST_ID_RE.fullmatch(incoming) else secrets.token_hex(16)
        request.trace_id = current_trace_id() or request.request_id
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request.request_id, trace_id=request.trace_id)

        response = self.get_response(request)

        is_api = request.path.startswith("/api/")
        is_django_error_page = response.get("Content-Type", "").startswith("text/html")
        if is_api and response.status_code >= 400 and is_django_error_page:
            code = _STATUS_CODES.get(response.status_code, "INTERNAL_ERROR" if response.status_code >= 500 else None)
            if code:
                original, response = response, json_error_response(request, code)
                for header, value in original.items():
                    if header.lower() not in ("content-type", "content-length"):
                        response.headers.setdefault(header, value)
                response.cookies = original.cookies
        response["X-Request-ID"] = request.request_id
        if is_api:
            response["X-API-Version"] = "1"
        subject = get_subject(request)
        logger.info(
            "http.request",
            request_id=request.request_id,
            route=getattr(request.resolver_match, "route", None),
            method=request.method,
            status=response.status_code,
            duration_ms=round((time.perf_counter() - started) * 1000, 1),
            subject_type=subject.type if subject else None,
        )
        return response

    def process_exception(self, request, exception):
        if request.path.startswith("/api/"):
            logger.error("http.unhandled_exception", exc_info=exception)
            return json_error_response(request, "INTERNAL_ERROR")
        return None


class SecurityHeadersMiddleware:
    """docs/09 §4 headers Django does not set itself: Content-Security-Policy and Permissions-Policy."""

    def __init__(self, get_response):
        self.get_response = get_response
        cdn = f" {settings.CDN_ORIGIN}" if settings.CDN_ORIGIN else ""
        # 3D models (GLB) load with fetch: published ones from the CDN, drafts in the console from signed storage
        # URLs (the storage endpoint, or S3 itself when no endpoint is set).
        endpoint = settings.STORAGE_PUBLIC_ENDPOINT_URL
        cdn += f" {urlsplit(endpoint).scheme}://{urlsplit(endpoint).netloc}" if endpoint else " https://*.amazonaws.com"
        published = urlsplit(settings.CDN_BASE_URL)  # where storage.public_url points (live try-on GLBs)
        if published.netloc and f"{published.scheme}://{published.netloc}" not in cdn:
            cdn += f" {published.scheme}://{published.netloc}"
        self.csp = (
            # media-src: home page videos (ADR-041) are published to the CDN like the GLBs
            # img-src https: — product images the source may show but not store come from the merchant's CDN
            f"default-src 'self'; img-src 'self' data: blob: https:{cdn}; connect-src 'self' blob:{cdn}; "
            f"script-src 'self' 'wasm-unsafe-eval'; worker-src 'self' blob:; media-src 'self' blob:{cdn}; "
            # 3D viewer web components (model-viewer) set inline styles; styles cannot run code, scripts stay strict.
            "style-src 'self' 'unsafe-inline'; "
            "frame-ancestors 'none'; base-uri 'self'"  # no form-action: it would block the Google sign-in redirect
        )

    def __call__(self, request):
        response = self.get_response(request)
        response.setdefault("Content-Security-Policy", self.csp)
        response.setdefault("Permissions-Policy", "camera=(self), microphone=()")
        return response
