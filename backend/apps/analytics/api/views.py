from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.core.services import ip_prefix
from apps.core.subjects import get_subject

from .. import services
from ..enums import DeviceClass, EventName

MAX_EVENTS = 50


class EventsThrottle(SimpleRateThrottle):
    scope = "events"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": ip_prefix(self.get_ident(request))}


class EventIn(serializers.Serializer):
    event_id = serializers.UUIDField()
    name = serializers.ChoiceField(choices=EventName.choices)
    occurred_at = serializers.DateTimeField()
    product = serializers.CharField(max_length=40, required=False, allow_blank=True)
    brand = serializers.CharField(max_length=40, required=False, allow_blank=True)
    properties = serializers.DictField(required=False)


class BatchIn(serializers.Serializer):
    events = EventIn(many=True, max_length=MAX_EVENTS, allow_empty=False)  # type: ignore[call-arg]
    session_id = serializers.CharField(max_length=40, required=False, allow_blank=True)  # anonymous tab session
    device_class = serializers.ChoiceField(choices=DeviceClass.choices, default=DeviceClass.UNKNOWN)
    app_version = serializers.CharField(max_length=20, required=False, allow_blank=True, default="")


class BatchOut(serializers.Serializer):
    accepted = serializers.IntegerField()


class EventBatchView(APIView):
    """POST /events/batch (docs/05 §2.11): max 50, deduplicated by event_id; without ANALYTICS consent only
    the essential events are kept."""

    permission_classes = [AllowAny]
    throttle_classes = [EventsThrottle]

    @extend_schema(request=BatchIn, responses={202: BatchOut})
    def post(self, request):
        data = BatchIn(data=request.data)
        data.is_valid(raise_exception=True)
        accepted = services.record_batch(
            subject=get_subject(request),
            session_id=data.validated_data.get("session_id", ""),
            events=data.validated_data["events"],
            device_class=data.validated_data["device_class"],
            app_version=data.validated_data["app_version"],
        )
        response = Response(BatchOut({"accepted": accepted}).data, status=202)
        response["Cache-Control"] = "private, no-store"
        return response
