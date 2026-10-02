"""GET /products/{id}/tryon-config (docs/05 §2.5): what the live mirror / 360° viewer loads for a product."""

from django.utils.cache import patch_vary_headers
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.catalog import selectors as catalog

from .. import selectors


class TryOnConfigOut(serializers.Serializer):
    mode = serializers.CharField()
    kind = serializers.CharField(required=False)
    asset_version = serializers.CharField(required=False)
    glb_url = serializers.CharField(required=False)
    lod = serializers.CharField(required=False)
    calibration = serializers.DictField(required=False)
    materials = serializers.ListField(child=serializers.DictField(), required=False)
    disclaimer_key = serializers.CharField(required=False)
    fallback = serializers.CharField(required=False)


def tryon_config(product, *, device: str = "MOBILE") -> dict:
    asset = selectors.asset_for_product(product)
    version = asset.active_version if asset else None
    if asset is None or version is None:
        return {"mode": "NONE", "fallback": "GALLERY"}
    lod = version.calibration.get("lod", {}).get("desktop" if device == "DESKTOP" else "mobile", "low")
    key = version.public_high_key if lod == "high" else version.public_low_key
    materials = [{"variant": row.variant.public_id, "overrides": row.overrides}
                 for row in version.materials.select_related("variant")]  # fmt: skip
    return {
        "mode": asset.mode,
        "kind": asset.kind,
        "asset_version": version.public_id,
        "glb_url": selectors.public_url(key),
        "lod": lod,
        "calibration": version.calibration,
        "materials": materials,
        "disclaimer_key": "tryon.disclaimer.live" if asset.mode == "LIVE_3D" else "tryon.disclaimer.viewer",
    }


class TryOnConfigView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses={200: TryOnConfigOut},
        parameters=[OpenApiParameter("device", str, enum=["MOBILE", "DESKTOP"]), OpenApiParameter("variant", str)],
    )
    def get(self, request, public_id):
        country = request._request.locale.country
        product = catalog.public_products(country.code if country else None).filter(public_id=public_id).first()
        if product is None:
            raise NotFound
        data = tryon_config(product, device=request.query_params.get("device", "MOBILE").upper())
        response = Response(TryOnConfigOut(data).data)
        response["Cache-Control"] = "public, max-age=60"
        patch_vary_headers(response, ("Cookie", "Accept-Language"))
        return response
