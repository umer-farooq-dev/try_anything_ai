from drf_spectacular.utils import extend_schema
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import SiteConfiguration
from .serializers import ConfigurationSerializer
from .services import public_configuration


class BootstrapView(APIView):
    permission_classes = [AllowAny]
    authentication_classes = []

    @extend_schema(responses=ConfigurationSerializer)
    def get(self, request):
        try:
            data = public_configuration()
        except SiteConfiguration.DoesNotExist:
            return Response({"code": "configuration_unavailable", "message": "Configuration is not ready."}, status=503)
        return Response(data, headers={"Cache-Control": "no-cache"})
