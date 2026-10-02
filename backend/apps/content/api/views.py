"""GET /pages/{slug} (docs/05 §2.5): a published ContentPage in the viewer's language."""

from django.utils.cache import patch_vary_headers
from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import selectors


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
