"""docs/05 §2.8: plans and the subject's entitlements/usage. Decisions come from `entitlements.decide` only."""

from django.utils.cache import patch_vary_headers
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.core.exceptions import DomainError
from apps.core.subjects import get_subject
from apps.localization import selectors as l10n

from .. import selectors
from ..services import entitlements


def languages(request) -> list[str]:
    return list(dict.fromkeys([request._request.locale.language.code, l10n.defaults()[0]]))


class MoneyOut(serializers.Serializer):
    amount = serializers.DecimalField(max_digits=12, decimal_places=2)
    currency = serializers.CharField()


class PriceOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    money = serializers.SerializerMethodField()
    interval = serializers.CharField()
    interval_count = serializers.IntegerField()

    def get_money(self, price) -> dict:
        return MoneyOut({"amount": price.amount, "currency": price.currency}).data


class FeatureOut(serializers.Serializer):
    key = serializers.CharField(source="feature.key")
    value = serializers.JSONField()
    reset_period = serializers.CharField()


class MarketingOut(serializers.Serializer):
    tagline = serializers.CharField()
    bullets = serializers.ListField(child=serializers.CharField())


class PlanOut(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    audience = serializers.CharField()
    trial_days = serializers.IntegerField()
    marketing = serializers.SerializerMethodField()
    prices = PriceOut(many=True, source="active_prices")
    features = FeatureOut(many=True, source="current_version.entitlements.all")

    def get_marketing(self, plan) -> dict:
        return MarketingOut({"tagline": plan.tagline, "bullets": plan.bullet_list}).data


class PlanRefOut(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    audience = serializers.CharField()


class EntitlementOut(serializers.Serializer):
    allowed = serializers.BooleanField()
    value = serializers.JSONField()
    reset_period = serializers.CharField()
    limit = serializers.IntegerField(allow_null=True)
    unlimited = serializers.BooleanField()
    used = serializers.IntegerField()
    reserved = serializers.IntegerField()
    remaining = serializers.IntegerField(allow_null=True)
    resets_at = serializers.DateTimeField(allow_null=True)


class EntitlementsOut(serializers.Serializer):
    plan = PlanRefOut(allow_null=True)
    features = serializers.DictField(child=EntitlementOut())
    brands = serializers.JSONField()
    categories = serializers.JSONField()


class UsageOut(serializers.Serializer):
    feature = serializers.CharField(source="feature.key")
    window_start = serializers.DateTimeField()
    window_end = serializers.DateTimeField(allow_null=True)
    consumed = serializers.IntegerField()
    reserved = serializers.IntegerField()
    limit = serializers.JSONField(source="limit_snapshot")


def entitlements_payload(subject, langs: list[str]) -> dict:
    data = entitlements.summary(subject=subject)
    version = data["plan_version"]
    plan = None
    if version is not None:
        plan = version.plan
        selectors.localize_plans([plan], langs)
    return {
        "plan": plan,
        "features": {key: decision.as_dict() for key, decision in data["features"].items()},
        "brands": data["brands"],
        "categories": data["categories"],
    }


def _private(response: Response) -> Response:
    response["Cache-Control"] = "private, no-store"
    return response


class PlansView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: PlanOut(many=True)})
    def get(self, request):
        response = Response(PlanOut(selectors.public_plans(languages(request)), many=True).data)
        response["Cache-Control"] = "public, max-age=60"
        patch_vary_headers(response, ("Cookie", "Accept-Language"))
        return response


class EntitlementsView(APIView):
    """GET /me/entitlements and /guest/entitlements: the same answer for the signed-in user or the guest."""

    permission_classes = [AllowAny]

    @extend_schema(responses={200: EntitlementsOut})
    def get(self, request):
        subject = get_subject(request)
        if subject is None:
            raise DomainError("SUBJECT_REQUIRED")
        return _private(Response(EntitlementsOut(entitlements_payload(subject, languages(request))).data))


class UsageView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: UsageOut(many=True)})
    def get(self, request):
        subject = get_subject(request)
        assert subject is not None  # IsAuthenticated
        return _private(Response(UsageOut(selectors.subject_counters(subject), many=True).data))
