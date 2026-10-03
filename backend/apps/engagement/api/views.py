"""docs/05 §2.10 engagement: favorites, looks, style profile and recommendations. Web and the Flutter app use the
same endpoints; every product shown is filtered to the viewer's country (ADR-027)."""

from typing import Any

from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog import selectors as catalog
from apps.catalog.api.serializers import ProductListItem
from apps.catalog.enums import ColorFamily
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.subjects import get_subject
from apps.localization import selectors as l10n

from .. import selectors, services
from ..enums import SIZE_KEYS, Occasion, ReasonCode, RecommendationContext


class EngagementView(APIView):
    permission_classes = [AllowAny]

    def subject(self):
        subject = get_subject(self.request)
        if subject is None:
            raise DomainError("SUBJECT_REQUIRED")  # client calls POST /guest/session first (docs/05 §1.2)
        return subject

    def user_id(self) -> int:
        subject = get_subject(self.request)
        if subject is None or subject.type != SubjectType.USER:
            raise DomainError("NOT_AUTHENTICATED")
        return subject.id

    def locale(self):
        return self.request._request.locale  # type: ignore[attr-defined]  # set by LocalizationMiddleware

    def country(self) -> str | None:
        country = self.locale().country
        return country.code if country else None

    def cards(self, products) -> dict:
        """Localizes the products in place; → serializer context for ProductListItem."""
        language = self.locale().language.code
        catalog.localize(languages=list(dict.fromkeys([language, l10n.defaults()[0]])), products=products)
        return {"since": catalog.new_arrival_since(), "language": language}

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        response["Cache-Control"] = "private, no-store"
        return response


# --- Favorites


class FavoriteIn(serializers.Serializer):
    product = serializers.CharField(max_length=40)
    variant = serializers.CharField(max_length=40, required=False, allow_blank=True)


class FavoriteOut(serializers.Serializer):
    product = ProductListItem()


class FavoritesView(EngagementView):
    @extend_schema(responses=FavoriteOut(many=True))
    def get(self, request):
        products = selectors.favorite_products(self.subject(), self.country())
        context = self.cards(products)
        return Response(FavoriteOut([{"product": p} for p in products], many=True, context=context).data)

    @extend_schema(request=FavoriteIn, responses={201: FavoriteOut})
    def post(self, request):
        subject = self.subject()
        data = FavoriteIn(data=request.data)
        data.is_valid(raise_exception=True)
        favorite = services.add_favorite(subject=subject, product_id=data.validated_data["product"],
                                         variant_id=data.validated_data.get("variant", ""),
                                         country=self.country())  # fmt: skip
        product = catalog.public_products(self.country()).get(pk=favorite.product_id)
        return Response(FavoriteOut({"product": product}, context=self.cards([product])).data, status=201)


class FavoriteView(EngagementView):
    @extend_schema(responses={204: None})
    def delete(self, request, product_id):
        services.remove_favorite(subject=self.subject(), product_id=product_id)
        return Response(status=204)


# --- Looks


class LookItemIn(serializers.Serializer):
    product = serializers.CharField(max_length=40)
    variant = serializers.CharField(max_length=40, required=False, allow_blank=True)


class LookIn(serializers.Serializer):
    title = serializers.CharField(max_length=80)
    items = LookItemIn(many=True)


class LookPatchIn(serializers.Serializer):
    title = serializers.CharField(max_length=80, required=False)
    items = LookItemIn(many=True, required=False)


class LookItemOut(serializers.Serializer):
    product = ProductListItem()
    variant = serializers.CharField(allow_null=True)


class LookOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    title = serializers.CharField()
    items = LookItemOut(many=True)
    created_at = serializers.DateTimeField()
    updated_at = serializers.DateTimeField()


class LooksMixin(EngagementView):
    def look_data(self, looks) -> Any:
        pairs = {look.pk: selectors.look_products(look, self.country()) for look in looks}
        context = self.cards([product for rows in pairs.values() for _, product in rows])
        data = [{"public_id": look.public_id, "title": look.title, "created_at": look.created_at,
                 "updated_at": look.updated_at,
                 "items": [{"product": product, "variant": item.variant.public_id if item.variant else None}
                           for item, product in pairs[look.pk]]} for look in looks]  # fmt: skip
        return LookOut(data, many=True, context=context).data


class LooksView(LooksMixin):
    @extend_schema(responses=LookOut(many=True))
    def get(self, request):
        return Response(self.look_data(list(selectors.looks(self.subject()))))

    @extend_schema(request=LookIn, responses={201: LookOut})
    def post(self, request):
        subject = self.subject()
        data = LookIn(data=request.data)
        data.is_valid(raise_exception=True)
        look = services.create_look(subject=subject, title=data.validated_data["title"],
                                    items=data.validated_data["items"], country=self.country())  # fmt: skip
        return Response(self.look_data([look])[0], status=201)


class LookView(LooksMixin):
    @extend_schema(responses=LookOut)
    def get(self, request, look_id):
        return Response(self.look_data([services.own_look(self.subject(), look_id)])[0])

    @extend_schema(request=LookPatchIn, responses=LookOut)
    def patch(self, request, look_id):
        subject = self.subject()
        data = LookPatchIn(data=request.data)
        data.is_valid(raise_exception=True)
        look = services.update_look(subject=subject, look_id=look_id, title=data.validated_data.get("title"),
                                    items=data.validated_data.get("items"), country=self.country())  # fmt: skip
        return Response(self.look_data([look])[0])

    @extend_schema(responses={204: None})
    def delete(self, request, look_id):
        services.delete_look(subject=self.subject(), look_id=look_id)
        return Response(status=204)


# --- Style profile (signed-in users)


class SizesSerializer(serializers.Serializer):
    top = serializers.CharField(max_length=20, required=False, allow_blank=True)
    bottom = serializers.CharField(max_length=20, required=False, allow_blank=True)
    shoe = serializers.CharField(max_length=20, required=False, allow_blank=True)
    ring = serializers.CharField(max_length=20, required=False, allow_blank=True)


class StyleProfileSerializer(serializers.Serializer):
    sizes = SizesSerializer(required=False)
    budget_min = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True, required=False)
    budget_max = serializers.DecimalField(max_digits=12, decimal_places=2, allow_null=True, required=False)
    currency = serializers.CharField(max_length=3, allow_blank=True, required=False)
    colors = serializers.ListField(child=serializers.ChoiceField(ColorFamily.choices), required=False)
    occasions = serializers.ListField(child=serializers.ChoiceField(Occasion.choices), required=False)
    disliked_tags = serializers.ListField(child=serializers.CharField(max_length=40), required=False, max_length=30)
    personalization_enabled = serializers.BooleanField(required=False)


class StyleProfileView(EngagementView):
    @extend_schema(responses=StyleProfileSerializer)
    def get(self, request):
        return Response(StyleProfileSerializer(services.style_profile(self.user_id())).data)

    @extend_schema(request=StyleProfileSerializer, responses=StyleProfileSerializer)
    def put(self, request):
        user_id = self.user_id()
        data = StyleProfileSerializer(data=request.data)
        data.is_valid(raise_exception=True)
        values = dict(data.validated_data)
        values["sizes"] = {k: v for k, v in (values.get("sizes") or {}).items() if k in SIZE_KEYS}
        profile = services.save_style_profile(user_id=user_id, data=values,
                                              currencies=list(l10n.currencies()))  # fmt: skip
        return Response(StyleProfileSerializer(profile).data)


class StyleProfileResetView(EngagementView):
    @extend_schema(request=None, responses=StyleProfileSerializer)
    def post(self, request):
        return Response(StyleProfileSerializer(services.reset_style_profile(user_id=self.user_id())).data)


# --- Recommendations


class RecommendationOut(serializers.Serializer):
    product = ProductListItem()
    reason_code = serializers.ChoiceField(choices=ReasonCode.choices)
    reason_text = serializers.CharField()


class RecommendationsView(EngagementView):
    @extend_schema(
        responses=RecommendationOut(many=True),
        parameters=[OpenApiParameter("context", str, enum=RecommendationContext.values),
                    OpenApiParameter("product", str, description="product id (prd_…) for context=pdp")],
    )  # fmt: skip
    def get(self, request):
        subject = self.subject()
        context = request.query_params.get("context", RecommendationContext.HOME)
        if context not in RecommendationContext.values:
            raise DomainError("VALIDATION_ERROR", fields={"context": ["invalid"]})
        product = None
        if context == RecommendationContext.PDP:
            product = (
                catalog.public_products(self.country())
                .filter(public_id=request.query_params.get("product", ""))
                .first()
            )
            if product is None:
                raise DomainError("VALIDATION_ERROR", fields={"product": ["not_found"]})
        rows = selectors.recommendations(subject=subject, context=context, product=product, country=self.country(),
                                         language=self.locale().language.code)  # fmt: skip
        return Response(RecommendationOut(rows, many=True, context=self.cards([r["product"] for r in rows])).data)
