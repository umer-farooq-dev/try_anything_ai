from rest_framework import serializers

from src.services.accounts.models import AccountDeletionRequest, ConsentRecord


class LivenessSerializer(serializers.Serializer):
    status = serializers.CharField()
    service = serializers.CharField()


class ReadinessSerializer(serializers.Serializer):
    status = serializers.CharField()
    database = serializers.CharField()
    cache = serializers.CharField()
    broker = serializers.CharField()
    storage = serializers.CharField()


class ProblemSerializer(serializers.Serializer):
    type = serializers.CharField()
    status = serializers.IntegerField()
    code = serializers.CharField()
    message = serializers.CharField()
    field_errors = serializers.DictField()
    trace_id = serializers.CharField()
    retryable = serializers.BooleanField()


class MetaSerializer(serializers.Serializer):
    api_version = serializers.CharField()
    service = serializers.CharField()
    request_id_header = serializers.CharField()


class ConsentRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = ("id", "kind", "granted", "policy_version", "recorded_at")
        read_only_fields = ("id", "recorded_at")


class AccountDeletionRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountDeletionRequest
        fields = ("id", "status", "requested_at", "scheduled_for", "cancelled_at")
        read_only_fields = fields


class AccountDataExportSerializer(serializers.Serializer):
    exported_at = serializers.DateTimeField()
    profile = serializers.DictField()
    consents = ConsentRecordSerializer(many=True)
    roles = serializers.ListField(child=serializers.CharField())
