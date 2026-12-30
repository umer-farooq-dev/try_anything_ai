"""docs/05 §2.5 tryon-config and §2.6 live try-on sessions. Web and the Flutter app use the same endpoints.

No request here carries an image, video frame or landmark: sessions send counts, timings and reasons only (ADR-012).
"""

import uuid
from datetime import timedelta

from django.templatetags.static import static
from django.utils.cache import patch_vary_headers
from drf_spectacular.utils import OpenApiParameter, extend_schema, extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle
from rest_framework.views import APIView

from apps.assets import selectors as assets
from apps.catalog import selectors as catalog
from apps.core.exceptions import DomainError
from apps.core.subjects import get_subject
from apps.subscriptions.features import HISTORY_DAYS
from apps.subscriptions.services import entitlements

from .. import services, vton
from ..enums import UPLOAD_TYPES, AlignmentReason, DeviceClass, FailureReason, SessionStatus, Tier

TRACKERS = {"NOSE_BRIDGE": "face", "EARLOBE_LEFT": "face", "EARLOBE_RIGHT": "face", "NECK_BASE": "face",
            "WRIST_CENTER": "hand", "FINGER": "hand", "BODY_CENTER": "pose"}  # fmt: skip
BUNDLED_MODELS = {"face": "vendor/mediapipe/models/face_landmarker.task",
                  "hand": "vendor/mediapipe/models/hand_landmarker.task",
                  "pose": "vendor/mediapipe/models/pose_landmarker_lite.task"}  # fmt: skip


class TryOnConfigOut(serializers.Serializer):
    mode = serializers.CharField()
    kind = serializers.CharField(required=False)
    asset_version = serializers.CharField(required=False)
    glb_url = serializers.CharField(required=False)
    glb_urls = serializers.DictField(child=serializers.CharField(), required=False)
    sprite_url = serializers.CharField(required=False)
    size_mm = serializers.DictField(child=serializers.FloatField(allow_null=True), required=False)
    lod = serializers.CharField(required=False)
    calibration = serializers.DictField(required=False)
    materials = serializers.ListField(child=serializers.DictField(), required=False)
    disclaimer_key = serializers.CharField(required=False)
    tracker = serializers.CharField(required=False)
    tracker_model_url = serializers.CharField(required=False)
    live = serializers.DictField(required=False)
    fallback = serializers.CharField(required=False)
    preparation = serializers.DictField(required=False)
    runtime = serializers.DictField(required=False)
    garment = serializers.DictField(required=False)


def _absolute(request, url: str) -> str:
    return url if url.startswith("http") else request.build_absolute_uri(url)


def live_payload(row) -> dict:
    """The console's live try-on tuning, as the engine (web or app) reads it."""
    return {
        "stable_frames": row.stable_frames,
        "min_confidence": float(row.min_confidence),
        "fps_floor": row.fps_floor,
        "low_fps_seconds": row.low_fps_seconds,
        "smoothing": {"min_cutoff": float(row.smoothing_min_cutoff), "beta": float(row.smoothing_beta)},
        "camera_fov_deg": float(row.camera_fov_deg),
        "anchor_points_mm": row.anchor_points,
        "head_size_mm": row.head_size_mm,
        "head_centre_mm": row.head_centre_mm,
        "wrist_size_mm": row.wrist_size_mm,
        "finger_width_mm": float(row.finger_width_mm),
        "earring_hide_yaw_deg": float(row.earring_hide_yaw_deg),
        "face_inset_mm": float(row.face_inset_mm),
        "lens": {"opacity": float(row.lens_opacity), "reflection": float(row.lens_reflection)},
        "guidance": {
            "min_face_share": float(row.guide_min_face_share),
            "max_face_share": float(row.guide_max_face_share),
            "centre_tolerance": float(row.guide_centre_tolerance),
            "min_light": float(row.guide_min_light),
        },
        "garment_fit": row.garment_fit,
    }


def tryon_config(product, *, device: str = "MOBILE", request=None, tier: str = "") -> dict:
    asset = assets.asset_for_product(product)
    version = asset.active_version if asset else None
    sprite = version is not None and version.format == "SPRITE"
    # P9-T06: with the kind's live try-on off, a photo cut-out has no other use, so it falls back like "no asset".
    if asset is None or version is None or (sprite and not assets.live_enabled(asset.kind)):
        readiness = assets.preparation_readiness(product)
        return {
            "mode": "NONE",
            "fallback": "GALLERY",
            "preparation": {"ready": readiness["ready"], "reasons": readiness["reasons"]},
        }
    live = assets.live_enabled(asset.kind)
    data: dict = {
        "mode": asset.mode if live else "VIEWER_360",
        "kind": asset.kind,
        "asset_version": version.public_id,
        "calibration": version.calibration,
        "materials": [
            {"variant": row.variant.public_id, "overrides": row.overrides}
            for row in version.materials.select_related("variant")
        ],  # fmt: skip
        "disclaimer_key": "tryon.disclaimer.live" if live else "tryon.disclaimer.viewer",
        # Shared web/Flutter runtime contract; frames and landmarks stay on-device.
        "runtime": {
            "engine_version": "f4",
            "frame_transport": "IMAGE_BITMAP",
            "privacy": "ON_DEVICE",
            "fallback": "GALLERY",
        },
    }
    garment_type = getattr(product.category, "garment_type", "NONE")
    if garment_type != "NONE":
        data["garment"] = {
            "type": garment_type,
            "tracker": "pose",
            "model_url": _absolute(request, static(BUNDLED_MODELS["pose"]))
            if request
            else static(BUNDLED_MODELS["pose"]),
            "required_landmarks": [11, 12, 23, 24],
            "occlusion": ["arms", "hands", "hair"],
            "mesh": "TORSO_DEFORMABLE",
        }
    if sprite:
        data.update(sprite_url=assets.public_url(version.public_sprite_key),
                    size_mm={"width": version.dimensions_mm.get("width"),
                             "height": version.dimensions_mm.get("height")})  # fmt: skip
    else:
        lod = version.calibration.get("lod", {}).get("desktop" if device == "DESKTOP" else "mobile", "low")
        lod = "low" if tier == "LOW" else lod  # P9: low-tier devices always get the light model
        data.update(glb_url=assets.public_url(version.public_high_key if lod == "high" else version.public_low_key),
                    glb_urls={"low": assets.public_url(version.public_low_key),
                              "high": assets.public_url(version.public_high_key)}, lod=lod)  # fmt: skip
    tracker = TRACKERS.get(version.calibration.get("anchor", ""))
    if data["mode"] in ("LIVE_2D", "LIVE_3D") and tracker:
        row = services.settings_row()
        url = getattr(row, f"{tracker}_model_url") or static(BUNDLED_MODELS[tracker])
        data.update(tracker=tracker, tracker_model_url=_absolute(request, url) if request else url,
                    live=live_payload(row))  # fmt: skip
    return data


class TryOnConfigView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(
        responses={200: TryOnConfigOut},
        parameters=[
            OpenApiParameter("device", str, enum=["MOBILE", "DESKTOP"]),
            OpenApiParameter("variant", str),
            OpenApiParameter("tier", str, enum=["LOW", "MID", "HIGH"]),
        ],  # fmt: skip
    )
    def get(self, request, public_id):
        country = request._request.locale.country
        product = catalog.public_products(country.code if country else None).filter(public_id=public_id).first()
        if product is None:
            raise NotFound
        data = tryon_config(product, device=request.query_params.get("device", "MOBILE").upper(), request=request,
                            tier=request.query_params.get("tier", "").upper())  # fmt: skip
        response = Response(TryOnConfigOut(data).data)
        response["Cache-Control"] = "public, max-age=60"
        patch_vary_headers(response, ("Cookie", "Accept-Language"))
        return response


# --- Sessions (P7-T07)


class TryOnThrottle(SimpleRateThrottle):
    scope = "tryon"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def _subject(request):
    subject = get_subject(request)
    if subject is None:
        raise DomainError("SUBJECT_REQUIRED")  # client calls POST /guest/session first (docs/05 §1.2)
    return subject


def _private(response: Response) -> Response:
    response["Cache-Control"] = "private, no-store"
    return response


class SessionIn(serializers.Serializer):
    product = serializers.CharField(max_length=40)
    variant = serializers.CharField(max_length=40, required=False, allow_blank=True)
    device_class = serializers.ChoiceField(choices=DeviceClass.choices)
    tier = serializers.ChoiceField(choices=Tier.choices, required=False, allow_blank=True)


class SessionOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    status = serializers.CharField()
    kind = serializers.CharField()
    reservation_expires_at = serializers.SerializerMethodField()

    def get_reservation_expires_at(self, session) -> str:
        abandon = services.settings_row().abandon_minutes
        return (session.started_at + timedelta(minutes=abandon)).isoformat()


class RenderedIn(serializers.Serializer):
    startup_ms = serializers.IntegerField(required=False, min_value=0, max_value=600_000)


class EndIn(serializers.Serializer):
    status = serializers.ChoiceField(choices=[SessionStatus.COMPLETED, SessionStatus.ABANDONED, SessionStatus.FAILED])
    failure_reason = serializers.ChoiceField(choices=FailureReason.choices, required=False, allow_blank=True)
    avg_fps = serializers.DecimalField(max_digits=5, decimal_places=1, required=False, min_value=0, max_value=240)


class SessionsView(APIView):
    """POST /tryon/sessions: consent CAMERA_LIVE + entitlement, reserves one TRYON_LIVE (F2)."""

    permission_classes = [AllowAny]
    throttle_classes = [TryOnThrottle]

    @extend_schema(
        request=SessionIn,
        responses={201: SessionOut},
        parameters=[OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)],
    )
    def post(self, request):
        subject = _subject(request)
        data = SessionIn(data=request.data)
        data.is_valid(raise_exception=True)
        key = request.headers.get("Idempotency-Key", "")
        try:
            uuid.UUID(key)
        except ValueError:
            raise DomainError("VALIDATION_ERROR", fields={"Idempotency-Key": ["required_uuid"]}) from None
        country = request._request.locale.country
        values = data.validated_data
        session = services.start_session(subject=subject, product_id=values["product"],
                                         variant_id=values.get("variant", ""), device_class=values["device_class"],
                                         tier=values.get("tier", ""), idempotency_key=key,
                                         country=country.code if country else None)  # fmt: skip
        return _private(Response(SessionOut(session).data, status=201))


class SessionRenderedView(APIView):
    """POST /tryon/sessions/{id}/rendered: first stable render → usage COMMIT (once)."""

    permission_classes = [AllowAny]

    @extend_schema(request=RenderedIn, responses={200: SessionOut})
    def post(self, request, public_id):
        data = RenderedIn(data=request.data)
        data.is_valid(raise_exception=True)
        session = services.mark_rendered(subject=_subject(request), session_id=public_id,
                                         startup_ms=data.validated_data.get("startup_ms"))  # fmt: skip
        return _private(Response(SessionOut(session).data))


class SessionEndView(APIView):
    """POST /tryon/sessions/{id}/end: COMPLETED | ABANDONED | FAILED; before the first render → RELEASE."""

    permission_classes = [AllowAny]

    @extend_schema(request=EndIn, responses={200: SessionOut})
    def post(self, request, public_id):
        data = EndIn(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        session = services.end_session(subject=_subject(request), session_id=public_id, status=values["status"],
                                       failure_reason=values.get("failure_reason", ""),
                                       avg_fps=values.get("avg_fps"))  # fmt: skip
        return _private(Response(SessionOut(session).data))


class AlignmentIn(serializers.Serializer):
    asset_version = serializers.CharField(max_length=40)
    device_class = serializers.ChoiceField(choices=DeviceClass.choices)
    reason = serializers.ChoiceField(choices=AlignmentReason.choices)


class AlignmentReportView(APIView):
    """POST /tryon/alignment-reports: "doesn't sit right" from the live mirror (P7-T11). No image, ever."""

    permission_classes = [AllowAny]
    throttle_classes = [TryOnThrottle]

    @extend_schema(request=AlignmentIn, responses={201: None})
    def post(self, request):
        data = AlignmentIn(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        services.report_alignment(subject=get_subject(request), asset_version_id=values["asset_version"],
                                  device_class=values["device_class"], reason=values["reason"])  # fmt: skip
        return Response(status=201)


# --- Photo try-on (Phase 8, docs/05 §2.7). DELETE works even while the feature is off: people can always remove
# their photos.


def _key(request) -> str:
    key = request.headers.get("Idempotency-Key", "")
    try:
        uuid.UUID(key)
    except ValueError:
        raise DomainError("VALIDATION_ERROR", fields={"Idempotency-Key": ["required_uuid"]}) from None
    return key


def _country(request) -> str | None:
    country = request._request.locale.country
    return country.code if country else None


class UploadIn(serializers.Serializer):
    content_type = serializers.ChoiceField(choices=list(UPLOAD_TYPES))
    bytes = serializers.IntegerField(min_value=1)
    reuse_allowed = serializers.BooleanField(default=False)


class UploadOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    status = serializers.CharField()
    reject_reason = serializers.CharField(allow_blank=True)
    expires_at = serializers.DateTimeField()


class UploadCreatedOut(UploadOut):
    upload_url = serializers.CharField()
    upload_headers = serializers.DictField(child=serializers.CharField())


class UploadsView(APIView):
    """POST /tryon/uploads: PHOTO_UPLOAD consent → a signed PUT bound to the type and exact size (max 10 MB)."""

    permission_classes = [AllowAny]
    throttle_classes = [TryOnThrottle]

    @extend_schema(request=UploadIn, responses={201: UploadCreatedOut})
    def post(self, request):
        subject = _subject(request)
        data = UploadIn(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        upload, put = vton.create_upload(subject=subject, content_type=values["content_type"], size=values["bytes"],
                                         reuse_allowed=values["reuse_allowed"])  # fmt: skip
        body = UploadOut(upload).data | {"upload_url": put["url"], "upload_headers": put["headers"]}
        return _private(Response(body, status=201))


class UploadView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: UploadOut})
    def get(self, request, public_id):
        vton.require_enabled(get_subject(request))
        return _private(Response(UploadOut(vton.own_upload(_subject(request), public_id)).data))

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        vton.delete_upload(subject=_subject(request), upload_id=public_id)
        return _private(Response(status=204))


class UploadCompleteView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: UploadOut})
    def post(self, request, public_id):
        vton.require_enabled(get_subject(request))
        upload = vton.complete_upload(subject=_subject(request), upload_id=public_id)
        return _private(Response(UploadOut(upload).data))


class JobIn(serializers.Serializer):
    upload = serializers.CharField(max_length=40)
    product = serializers.CharField(max_length=40)
    variant = serializers.CharField(max_length=40)


class VariantIn(serializers.Serializer):
    variant = serializers.CharField(max_length=40)


class ResultOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    url = serializers.SerializerMethodField()
    urls = serializers.SerializerMethodField()  # ADR-040: the front picture, then the back when one was made
    views = serializers.SerializerMethodField()  # "FRONT" / "BACK" for each of `urls`
    expires_at = serializers.DateTimeField()

    def get_url(self, result) -> str:
        return vton.result_url(result)

    def get_urls(self, result) -> list[str]:
        return vton.result_urls(result)

    def get_views(self, result) -> list[str]:
        return vton.result_views(result)


class JobOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    status = serializers.CharField()
    progress = serializers.IntegerField()
    error_code = serializers.CharField(allow_blank=True)
    variant = serializers.CharField(source="variant.public_id")
    result = serializers.SerializerMethodField()

    @extend_schema_field(ResultOut(allow_null=True))
    def get_result(self, job):
        result = vton.live_result(job)
        return ResultOut(result).data if result else None


IDEMPOTENCY = [OpenApiParameter("Idempotency-Key", str, OpenApiParameter.HEADER, required=True)]


class JobsView(APIView):
    """POST /tryon/jobs: reserves one TRYON_PHOTO, or returns the cached result for (photo, colour) free."""

    permission_classes = [AllowAny]
    throttle_classes = [TryOnThrottle]

    @extend_schema(request=JobIn, responses={202: JobOut}, parameters=IDEMPOTENCY)
    def post(self, request):
        subject = _subject(request)
        data = JobIn(data=request.data)
        data.is_valid(raise_exception=True)
        values = data.validated_data
        job = vton.create_job(subject=subject, upload_id=values["upload"], product_id=values["product"],
                              variant_id=values["variant"], idempotency_key=_key(request),
                              country=_country(request))  # fmt: skip
        return _private(Response(JobOut(job).data, status=202))


class JobView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={200: JobOut})
    def get(self, request, public_id):
        vton.require_enabled(get_subject(request))
        return _private(Response(JobOut(vton.own_job(_subject(request), public_id)).data))


class JobVariantView(APIView):
    permission_classes = [AllowAny]
    throttle_classes = [TryOnThrottle]

    @extend_schema(request=VariantIn, responses={202: JobOut}, parameters=IDEMPOTENCY)
    def post(self, request, public_id):
        subject = _subject(request)
        data = VariantIn(data=request.data)
        data.is_valid(raise_exception=True)
        job = vton.switch_variant(subject=subject, job_id=public_id, variant_id=data.validated_data["variant"],
                                  idempotency_key=_key(request), country=_country(request))  # fmt: skip
        return _private(Response(JobOut(job).data, status=202))


class JobCancelView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(request=None, responses={200: JobOut})
    def post(self, request, public_id):
        return _private(Response(JobOut(vton.cancel_job(subject=_subject(request), job_id=public_id)).data))


class ResultView(APIView):
    permission_classes = [AllowAny]

    @extend_schema(responses={204: None})
    def delete(self, request, public_id):
        vton.delete_result(subject=_subject(request), result_id=public_id)
        return _private(Response(status=204))


class HistoryItemOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    product = serializers.CharField(source="job.product.public_id")
    variant = serializers.CharField(source="variant.public_id")
    url = serializers.SerializerMethodField()
    created_at = serializers.DateTimeField()
    expires_at = serializers.DateTimeField()

    def get_url(self, result) -> str:
        return vton.result_url(result)


class HistoryView(APIView):
    """GET /me/tryon-history (signed-in users): photo try-on results within the plan's HISTORY_DAYS."""

    permission_classes = [AllowAny]

    @extend_schema(responses={200: HistoryItemOut(many=True)})
    def get(self, request):
        subject = get_subject(request)
        if subject is None or subject.type != "USER":
            raise DomainError("NOT_AUTHENTICATED")
        decision = entitlements.decide(subject=subject, feature=HISTORY_DAYS)
        days = int(decision.value.get("days", 0)) if decision.allowed else 0
        rows = list(vton.history(subject=subject, days=days)[:100])
        return _private(Response(HistoryItemOut(rows, many=True).data))
