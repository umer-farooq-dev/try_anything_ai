from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from src.core.health import readiness

from .errors import ServiceUnavailable
from .serializers import LivenessSerializer, MetaSerializer, ProblemSerializer, ReadinessSerializer


class LivenessView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(responses=LivenessSerializer)
    def get(self, request):
        return Response({"status": "ok", "service": "tryanything-api"})


class ReadinessView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    @extend_schema(responses={200: ReadinessSerializer, (503, "application/problem+json"): ProblemSerializer})
    def get(self, request):
        checks = readiness()
        if "error" in checks.values():
            raise ServiceUnavailable
        return Response({"status": "ok", **checks}, headers={"Cache-Control": "no-store"})


class MetaView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    @extend_schema(responses=MetaSerializer)
    def get(self, request):
        return Response({"api_version": "1", "service": "tryanything-api", "request_id_header": "X-Request-ID"})
