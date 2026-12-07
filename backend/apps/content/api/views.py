"""GET /pages/{slug} (docs/05 §2.5): a published ContentPage in the viewer's language."""

import hashlib
import json

from django.utils.cache import patch_vary_headers
from drf_spectacular.utils import extend_schema, inline_serializer
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import selectors
from ..models import NavigationMenu, PageLayout, SiteIdentity


class PageOut(serializers.Serializer):
    slug = serializers.SlugField()
    title = serializers.CharField()
    body_html = serializers.CharField()
    policy_version = serializers.CharField(allow_blank=True)


class PageLinkOut(serializers.Serializer):
    slug = serializers.SlugField()
    title = serializers.CharField()


def _public(response: Response) -> Response:
    response["Cache-Control"] = "public, max-age=300"
    patch_vary_headers(response, ("Cookie", "Accept-Language"))
    return response


class PageListView(APIView):
    """GET /pages — every published page as {slug, title} in the viewer's language (app menu / footer)."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: PageLinkOut(many=True)})
    def get(self, request):
        links = selectors.page_links(request._request.locale.language.code)
        return _public(Response(PageLinkOut(links, many=True).data))


class PageView(APIView):
    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(responses={200: PageOut})
    def get(self, request, slug):
        page = selectors.published_page(slug, request._request.locale.language.code)
        if page is None:
            raise NotFound
        return _public(Response(PageOut(page).data))


def _language_code(request) -> str:
    locale = getattr(getattr(request, "_request", None), "locale", None)
    language = getattr(locale, "language", None)
    return getattr(language, "code", "en")


def _versioned(response: Response, payload: dict) -> Response:
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:24]
    etag = f'"{digest}"'
    response["ETag"] = etag
    response["X-Content-Version"] = digest
    response["Cache-Control"] = "public, max-age=300, stale-while-revalidate=60"
    patch_vary_headers(response, ("Cookie", "Accept-Language"))
    return response


class SiteConfigView(APIView):
    """GET /site/config — the single published identity/theme contract for web and Flutter."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(
        responses=inline_serializer(
            "SiteConfig",
            {
                "site": serializers.DictField(),
                "theme": serializers.DictField(),
                "content_version": serializers.IntegerField(),
            },
        )
    )
    def get(self, request):
        identity, _ = SiteIdentity.objects.get_or_create(pk=1)
        payload = {
            "site": {
                "name": identity.site_name,
                "tagline": identity.tagline,
                "logo_url": identity.logo_url,
                "favicon_url": identity.favicon_url,
            },
            "theme": {"key": identity.theme_key},
            "content_version": identity.content_version,
        }
        if request.headers.get("If-None-Match"):
            probe = _versioned(Response(), payload)["ETag"]
            if request.headers["If-None-Match"] == probe:
                return Response(status=304, headers={"ETag": probe})
        return _versioned(Response(payload), payload)


class NavigationView(APIView):
    """GET /site/navigation — latest published menu per requested location."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(
        responses=inline_serializer(
            "Navigation",
            {
                "location": serializers.CharField(),
                "version": serializers.IntegerField(),
                "items": serializers.ListField(),
                "content_version": serializers.IntegerField(),
            },
        )
    )
    def get(self, request):
        location = request.query_params.get("location", "header")
        menu = NavigationMenu.objects.filter(location=location, status="PUBLISHED").order_by("-version").first()
        if menu is None:
            return Response({"location": location, "version": 0, "items": [], "content_version": 0})
        payload = {
            "location": menu.location,
            "version": menu.version,
            "items": menu.items,
            "content_version": menu.content_version,
        }
        return _versioned(Response(payload), payload)


class PageLayoutView(APIView):
    """GET /site/pages/{slug}/layout — latest published section layout."""

    permission_classes = [AllowAny]
    authentication_classes: list = []

    @extend_schema(
        responses=inline_serializer(
            "PageLayout",
            {
                "slug": serializers.SlugField(),
                "version": serializers.IntegerField(),
                "sections": serializers.ListField(),
                "content_version": serializers.IntegerField(),
            },
        )
    )
    def get(self, request, slug):
        layout = PageLayout.objects.filter(slug=slug, status="PUBLISHED").order_by("-version").first()
        if layout is None:
            raise NotFound
        payload = {
            "slug": layout.slug,
            "version": layout.version,
            "sections": layout.sections,
            "content_version": layout.content_version,
        }
        return _versioned(Response(payload), payload)
