"""Test-only endpoints exercising the core API plumbing."""

from django.urls import path
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.models import AuditEvent


class DomainErrorView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        raise DomainError("QUOTA_EXCEEDED", details={"feature": "TRYON_LIVE"})


class CrashView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        raise RuntimeError("secret internal detail")


class PrivateView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        return Response({})


class ValidateView(APIView):
    permission_classes = [AllowAny]

    class Input(serializers.Serializer):
        email = serializers.EmailField()

    def post(self, request):
        self.Input(data=request.data).is_valid(raise_exception=True)
        return Response({})


class AuditSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditEvent
        fields = ["action"]


class AuditListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    serializer_class = AuditSerializer
    queryset = AuditEvent.objects.all()


urlpatterns = [
    path("api/v1/test/domain-error", DomainErrorView.as_view()),
    path("api/v1/test/crash", CrashView.as_view()),
    path("api/v1/test/private", PrivateView.as_view()),
    path("api/v1/test/validate", ValidateView.as_view()),
    path("api/v1/test/audit", AuditListView.as_view()),
]
