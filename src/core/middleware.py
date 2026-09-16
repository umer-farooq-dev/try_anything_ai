import logging
import re
import secrets
import time

from src.api.errors import django_problem

REQUEST_ID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{8,128}$")


class RequestIDMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        started = time.perf_counter()
        incoming = request.headers.get("X-Request-ID", "")
        request.request_id = (
            incoming if REQUEST_ID_PATTERN.fullmatch(incoming) else secrets.token_hex(16)
        )
        response = self.get_response(request)
        if request.path.startswith("/api/") and response.status_code >= 400:
            if response.get("Content-Type", "").split(";")[0] != "application/problem+json":
                original = response
                response = django_problem(request, original.status_code)
                for header, value in original.items():
                    if header.lower() not in {"content-type", "content-length", "content-encoding", "cache-control", "etag"}:
                        response[header] = value
                response.cookies = original.cookies
        response["X-Request-ID"] = request.request_id
        if request.path.startswith("/api/"):
            response["X-API-Version"] = "1"
        logging.getLogger("http.requests").info("request_completed", extra={
            "trace_id": request.request_id, "status": response.status_code,
            "duration_ms": round((time.perf_counter() - started) * 1000, 2),
            "route": getattr(getattr(request, "resolver_match", None), "view_name", None),
        })
        return response
