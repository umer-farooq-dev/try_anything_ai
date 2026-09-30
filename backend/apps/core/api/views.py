from django.conf import settings
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from waffle import flag_is_active, switch_is_active

from ..health import readiness

# Features the web/Flutter clients may read; everything else stays server-side (docs/13 §8).
PUBLIC_SWITCHES = ("vton_enabled", "vton_guest_demo", "recommendations_enabled", "maintenance_mode")
PUBLIC_FLAGS = ("live_tryon_watch", "live_tryon_earrings")


class PublicAPIView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    throttle_classes = []


class LivenessView(PublicAPIView):
    @extend_schema(responses=inline_serializer("Liveness", {"status": serializers.CharField()}))
    def get(self, request):
        return Response({"status": "ok"})


class ReadinessView(PublicAPIView):
    @extend_schema(
        responses={
            200: inline_serializer(
                "Readiness",
                {"status": serializers.CharField(), "checks": serializers.DictField(child=serializers.CharField())},
            ),
            503: None,
        }
    )
    def get(self, request):
        checks = readiness()
        ready = all(value == "ok" for value in checks.values())
        response = Response(
            {"status": "ok" if ready else "unavailable", "checks": checks}, status=200 if ready else 503
        )
        response["Cache-Control"] = "no-store"
        return response


class MetaView(PublicAPIView):
    @extend_schema(
        responses=inline_serializer(
            "Meta",
            {
                "api_version": serializers.CharField(),
                "min_web_version": serializers.CharField(),
                "features": serializers.DictField(child=serializers.BooleanField()),
            },
        )
    )
    def get(self, request):
        features = {name: switch_is_active(name) for name in PUBLIC_SWITCHES}
        features |= {name: flag_is_active(request, name) for name in PUBLIC_FLAGS}
        return Response({"api_version": "1", "min_web_version": settings.MIN_WEB_VERSION, "features": features})
