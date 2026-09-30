from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.core.services import ip_prefix

from .. import services


class GuestSessionOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    expires_at = serializers.DateTimeField()


class GuestCreateThrottle(SimpleRateThrottle):
    """docs/05 §1.9: 10 guest-session creations per hour per IP prefix (refreshes are not counted)."""

    scope = "guest_session_create"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": ip_prefix(self.get_ident(request))}


class GuestSessionView(APIView):
    """POST /guest/session — create a guest, or refresh the caller's live one (ADR-005)."""

    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: GuestSessionOut, 429: OpenApiResponse(description="RATE_LIMITED")})
    def post(self, request):
        guest = services.guest_from_cookie(request.COOKIES.get(services.GUEST_COOKIE))
        if guest is not None:
            services.refresh_guest(guest)
            cookie_value = request.COOKIES[services.GUEST_COOKIE]
        else:
            throttle = GuestCreateThrottle()
            if not throttle.allow_request(request, self):
                self.throttled(request, throttle.wait() or 0.0)
            guest, cookie_value = services.create_guest(request)
        response = Response(GuestSessionOut(guest).data)
        response.set_cookie(
            services.GUEST_COOKIE,
            cookie_value,
            expires=guest.expires_at,
            httponly=True,
            secure=request.is_secure(),
            samesite="Lax",
        )
        response["Cache-Control"] = "private, no-store"
        return response
