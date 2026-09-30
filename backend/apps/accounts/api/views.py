from drf_spectacular.utils import OpenApiResponse, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.services import ip_prefix
from apps.core.subjects import get_subject

from .. import selectors, services
from ..enums import ConsentPurpose, ConsentSource


class GuestSessionOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    expires_at = serializers.DateTimeField()


class GuestSessionIn(serializers.Serializer):
    # Only when a previous call answered VALIDATION_ERROR with details.captcha (risky guest, OQ-5).
    captcha_token = serializers.CharField(max_length=2048, required=False, default="", allow_blank=True)


class GuestCreateThrottle(SimpleRateThrottle):
    """docs/05 §1.9: 10 guest-session creations per hour per IP prefix (refreshes are not counted)."""

    scope = "guest_session_create"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": ip_prefix(self.get_ident(request))}


class GuestSessionView(APIView):
    """POST /guest/session — create a guest, or refresh the caller's live one (ADR-005)."""

    permission_classes = [AllowAny]

    @extend_schema(
        request=GuestSessionIn,
        responses={
            200: GuestSessionOut,
            400: OpenApiResponse(description="VALIDATION_ERROR; details.captcha = {provider, site_key} when required"),
            429: OpenApiResponse(description="RATE_LIMITED"),
        },
    )
    def post(self, request):
        guest = services.guest_from_cookie(request.COOKIES.get(services.GUEST_COOKIE))
        if guest is not None:
            services.refresh_guest(guest)
        else:
            throttle = GuestCreateThrottle()
            if not throttle.allow_request(request, self):
                self.throttled(request, throttle.wait() or 0.0)
            data = GuestSessionIn(data=request.data)
            data.is_valid(raise_exception=True)
            guest = services.create_guest_session(request=request, captcha_token=data.validated_data["captcha_token"])
        response = Response(GuestSessionOut(guest).data)
        response.set_cookie(
            services.GUEST_COOKIE,
            services.guest_cookie_value(guest),
            expires=guest.expires_at,
            httponly=True,
            secure=request.is_secure(),
            samesite="Lax",
        )
        response["Cache-Control"] = "private, no-store"
        return response


def _subject(request):
    subject = get_subject(request)
    if subject is None:
        raise DomainError("SUBJECT_REQUIRED")  # client calls POST /guest/session first (docs/05 §1.2)
    return subject


class ConsentStateOut(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=ConsentPurpose.choices)
    granted = serializers.BooleanField(allow_null=True)
    policy_version = serializers.CharField(allow_null=True)
    current_policy_version = serializers.CharField(allow_null=True)
    up_to_date = serializers.BooleanField()
    recorded_at = serializers.DateTimeField(allow_null=True)


class ConsentIn(serializers.Serializer):
    purpose = serializers.ChoiceField(choices=ConsentPurpose.choices)
    granted = serializers.BooleanField()
    policy_version = serializers.CharField(max_length=20, allow_blank=True)


class ConsentsView(APIView):
    """GET/POST /me/consents — current state per purpose; each POST appends a ConsentRecord (docs/05 §2.4)."""

    permission_classes = [AllowAny]  # user or guest subject, checked below

    @extend_schema(responses={200: ConsentStateOut(many=True)})
    def get(self, request):
        response = Response(ConsentStateOut(selectors.consent_state(_subject(request)), many=True).data)
        response["Cache-Control"] = "private, no-store"
        return response

    @extend_schema(request=ConsentIn, responses={201: ConsentStateOut})
    def post(self, request):
        subject = _subject(request)
        data = ConsentIn(data=request.data)
        data.is_valid(raise_exception=True)
        services.record_consent(subject=subject, source=ConsentSource.WEB, **data.validated_data)
        state = next(s for s in selectors.consent_state(subject) if s["purpose"] == data.validated_data["purpose"])
        response = Response(ConsentStateOut(state).data, status=201)
        response["Cache-Control"] = "private, no-store"
        return response
