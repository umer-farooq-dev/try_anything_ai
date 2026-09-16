from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from src.configuration.models import Language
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


class AccountPreferencesSerializer(serializers.Serializer):
    preferred_language = serializers.SlugRelatedField(
        slug_field="code", queryset=Language.objects.filter(enabled=True), allow_null=True, required=False,
    )
    timezone = serializers.CharField(max_length=64, required=False)

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise serializers.ValidationError("Use a valid IANA timezone name.") from exc
        return value

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=list(validated_data))
        return instance

    def create(self, validated_data):
        raise NotImplementedError
