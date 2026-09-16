from rest_framework import serializers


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
