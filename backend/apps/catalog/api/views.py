"""Public catalog API (docs/05 §2.5). Read-only, anyone may call it; cached by ETag for 60 s (§1.7)."""

from typing import Any

from django.conf import settings
from django.utils.cache import get_conditional_response, patch_vary_headers, set_response_etag
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework.exceptions import NotFound
from rest_framework.generics import GenericAPIView
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from apps.core.api.pagination import CursorPagination
from apps.core.exceptions import DomainError
from apps.core.services import ip_prefix
from apps.localization import selectors as l10n

from .. import selectors
from . import serializers as s

GEO_HEADER = (settings.GEO_COUNTRY_HEADER,) if settings.GEO_COUNTRY_HEADER else ()


class CatalogThrottle(SimpleRateThrottle):
    """docs/05 §1.9: 120 catalog requests per minute per IP prefix."""

    scope = "anon_catalog"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": ip_prefix(self.get_ident(request))}


class CatalogView(GenericAPIView):
    permission_classes = [AllowAny]
    throttle_classes = [CatalogThrottle]
    pagination_class: Any = None

    def finalize_response(self, request, response, *args, **kwargs):
        response = super().finalize_response(request, response, *args, **kwargs)
        if response.status_code == 200:
            response.render()
            response["Cache-Control"] = "public, max-age=60, stale-while-revalidate=300"
            patch_vary_headers(response, ("Cookie", "Accept-Language", *GEO_HEADER))  # ADR-027: varies by country
            set_response_etag(response)
            response = get_conditional_response(request, etag=response["ETag"], response=response)
        return response

    def context(self, **extra) -> dict:
        return {"since": selectors.new_arrival_since(), "language": self.locale().language.code} | extra

    def country(self) -> str | None:
        """ADR-027 viewer country; None (unknown) filters nothing."""
        country = self.locale().country
        return country.code if country else None

    def languages(self) -> list[str]:
        """Translation order (ADR-026): the viewer's language, then the default language; else the source text."""
        return list(dict.fromkeys([self.locale().language.code, l10n.defaults()[0]]))

    def locale(self):
        return self.request._request.locale  # type: ignore[attr-defined]  # set by LocalizationMiddleware

    def query(self, serializer_class):
        params = serializer_class(data=self.request.query_params)
        params.is_valid(raise_exception=True)
        return params.validated_data


class ProductPageView(CatalogView):
    """A cursor-paginated product list; `?sort=` decides the cursor order."""

    pagination_class = CursorPagination

    def products(self, rows, filters):
        rows, self.cursor_ordering = selectors.filter_products(rows, filters=filters, country=self.country())
        page = self.paginate_queryset(rows.order_by(*self.cursor_ordering))
        selectors.localize(languages=self.languages(), products=page)
        return self.get_paginated_response(s.ProductListItem(page, many=True, context=self.context()).data)

    def filters(self) -> dict:
        filters = self.query(s.ProductFiltersIn)
        filters.setdefault("currency", self.locale().currency.code)
        return filters


_LIST_PARAMS = [
    OpenApiParameter(name, many=True, type=str)
    for name in ("brand", "color", "size", "gender", "tryon_mode")
] + [
    OpenApiParameter(name, type=str) for name in ("category", "q", "price_min", "price_max", "currency", "sort")
] + [OpenApiParameter(name, type=bool) for name in ("in_stock", "new_arrivals")]  # fmt: skip


class ProductListView(ProductPageView):
    @extend_schema(parameters=_LIST_PARAMS, responses=s.ProductListItem(many=True))
    def get(self, request):
        return self.products(selectors.public_products(self.country()), self.filters())


class BrandNewArrivalsView(ProductPageView):
    @extend_schema(parameters=_LIST_PARAMS, responses=s.ProductListItem(many=True))
    def get(self, request, slug):
        brand = selectors.public_brand(slug)
        if brand is None:
            raise NotFound
        filters = self.filters() | {"new_arrivals": True}
        return self.products(selectors.public_products(self.country()).filter(brand=brand), filters)


class ProductDetailView(CatalogView):
    @extend_schema(responses=s.ProductDetail)
    def get(self, request, slug):
        product = selectors.public_product(slug, self.country())
        if product is None:
            target = selectors.merged_target(slug)
            if target is not None:  # ADR-028: the website 301s; API clients follow details.merged_into
                raise DomainError("NOT_FOUND", details={"merged_into": target.slug})
            raise NotFound
        selectors.localize(languages=self.languages(), products=[product])
        media = list(product.media.all())
        return Response(s.ProductDetail(product, context=self.context(media=media, request=request)).data)


class BrandListView(CatalogView):
    pagination_class = CursorPagination

    @extend_schema(parameters=[s.BrandFiltersIn], responses=s.BrandItem(many=True))
    def get(self, request):
        filters = self.query(s.BrandFiltersIn)
        self.cursor_ordering = ("name", "id")
        rows = selectors.public_brands(
            search=filters.get("q", ""), tier=filters.get("tier", ""), letter=filters.get("letter", "")
        )
        page = self.paginate_queryset(rows.order_by(*self.cursor_ordering))
        selectors.localize(languages=self.languages(), brands=page)
        return self.get_paginated_response(s.BrandItem(page, many=True).data)


class BrandDetailView(CatalogView):
    @extend_schema(responses=s.BrandDetail)
    def get(self, request, slug):
        brand = selectors.public_brand(slug)
        if brand is None:
            raise NotFound
        selectors.localize(languages=self.languages(), brands=[brand])
        context = {"categories": selectors.brand_categories(brand, self.languages(), self.country())}
        return Response(s.BrandDetail(brand, context=context).data)


class CategoryTreeView(CatalogView):
    @extend_schema(responses=s.CategoryNode(many=True))
    def get(self, request):
        return Response(selectors.category_tree(self.languages()))


class SuggestView(CatalogView):
    @extend_schema(parameters=[s.SuggestIn], responses=s.SuggestOut)
    def get(self, request):
        query = self.query(s.SuggestIn)["q"]
        found = selectors.suggest(query, self.country())
        selectors.localize(languages=self.languages(), products=found["products"], brands=found["brands"])
        return Response(s.SuggestOut(found).data)


class HomeView(CatalogView):
    @extend_schema(responses=s.HomeOut)
    def get(self, request):
        return Response(s.HomeOut(selectors.home(self.languages(), self.country()), context=self.context()).data)
