from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from src.api.errors import ServiceUnavailable
from src.api.serializers import ProblemSerializer

from .models import SiteConfiguration
from .serializers import ConfigurationSerializer
from .services import public_configuration


class BootstrapView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses={200: ConfigurationSerializer, (503, "application/problem+json"): ProblemSerializer})
    def get(self, request):
        try:
            language = request.query_params.get("language") or request.COOKIES.get("language")
            data = public_configuration(language)
        except SiteConfiguration.DoesNotExist as exc:
            raise ServiceUnavailable from exc
        return Response(data, headers={"Cache-Control": "no-cache"})
