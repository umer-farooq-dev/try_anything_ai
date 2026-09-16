from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from src.configuration.audit import AuditEvent
from src.core.health import readiness
from src.services.accounts.models import AccountDeletionRequest

from .errors import ServiceUnavailable
from .serializers import (
    AccountDataExportSerializer,
    AccountDeletionRequestSerializer,
    AccountPreferencesSerializer,
    ConsentRecordSerializer,
    LivenessSerializer,
    MetaSerializer,
    ProblemSerializer,
    ReadinessSerializer,
)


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


class ConsentView(APIView):
    serializer_class = ConsentRecordSerializer

    @extend_schema(responses=ConsentRecordSerializer(many=True))
    def get(self, request):
        return Response(ConsentRecordSerializer(request.user.consent_records.all(), many=True).data)

    @extend_schema(request=ConsentRecordSerializer, responses={201: ConsentRecordSerializer})
    def post(self, request):
        serializer = ConsentRecordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                record = serializer.save(user=request.user)
                AuditEvent.objects.create(
                    actor_id_snapshot=str(request.user.pk), action="account.consent.recorded",
                    target=f"consent:{record.pk}", trace_id=getattr(request, "request_id", ""),
                )
        except IntegrityError:
            return Response({"policy_version": ["Consent for this policy version is already recorded."]}, status=409)
        return Response(ConsentRecordSerializer(record).data, status=status.HTTP_201_CREATED)


class AccountDataExportView(APIView):
    serializer_class = AccountDataExportSerializer

    @extend_schema(responses=AccountDataExportSerializer)
    def get(self, request):
        user = request.user
        AuditEvent.objects.create(
            actor_id_snapshot=str(user.pk), action="account.data_exported", target=f"user:{user.pk}",
            trace_id=getattr(request, "request_id", ""),
        )
        return Response({
            "exported_at": timezone.now(),
            "profile": {
                "id": user.pk, "email": user.email, "username": user.username,
                "first_name": user.first_name, "last_name": user.last_name,
                "phone_number": user.phone_number, "date_joined": user.date_joined,
                "preferred_language": user.preferred_language.code if user.preferred_language else None,
                "timezone": user.timezone,
            },
            "consents": ConsentRecordSerializer(user.consent_records.all(), many=True).data,
            "roles": list(user.groups.values_list("name", flat=True)),
        }, headers={"Cache-Control": "no-store", "Content-Disposition": 'attachment; filename="tryanything-data.json"'})


class AccountDeletionView(APIView):
    serializer_class = AccountDeletionRequestSerializer

    @extend_schema(responses=AccountDeletionRequestSerializer(many=True))
    def get(self, request):
        return Response(AccountDeletionRequestSerializer(request.user.deletion_requests.all(), many=True).data)

    @extend_schema(responses={201: AccountDeletionRequestSerializer})
    def post(self, request):
        deletion, created = AccountDeletionRequest.objects.get_or_create(
            user=request.user,
            status=AccountDeletionRequest.Status.SCHEDULED,
            defaults={"scheduled_for": timezone.now() + timedelta(days=settings.ACCOUNT_DELETION_GRACE_DAYS)},
        )
        if created:
            AuditEvent.objects.create(
                actor_id_snapshot=str(request.user.pk), action="account.deletion_scheduled",
                target=f"deletion:{deletion.pk}", trace_id=getattr(request, "request_id", ""),
            )
        return Response(AccountDeletionRequestSerializer(deletion).data, status=201 if created else 200)

    @extend_schema(responses={200: AccountDeletionRequestSerializer})
    def delete(self, request):
        deletion = request.user.deletion_requests.filter(status=AccountDeletionRequest.Status.SCHEDULED).first()
        if deletion is None:
            return Response({"detail": "No scheduled deletion request exists."}, status=404)
        deletion.status = AccountDeletionRequest.Status.CANCELLED
        deletion.cancelled_at = timezone.now()
        deletion.save(update_fields=["status", "cancelled_at"])
        AuditEvent.objects.create(
            actor_id_snapshot=str(request.user.pk), action="account.deletion_cancelled",
            target=f"deletion:{deletion.pk}", trace_id=getattr(request, "request_id", ""),
        )
        return Response(AccountDeletionRequestSerializer(deletion).data)


class AccountPreferencesView(APIView):
    serializer_class = AccountPreferencesSerializer

    def get(self, request):
        return Response(AccountPreferencesSerializer(request.user).data)

    def patch(self, request):
        serializer = AccountPreferencesSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        serializer.save()
        AuditEvent.objects.create(
            actor_id_snapshot=str(request.user.pk), action="account.preferences.updated",
            target=f"user:{request.user.pk}", trace_id=getattr(request, "request_id", ""),
        )
        return Response(serializer.data)
