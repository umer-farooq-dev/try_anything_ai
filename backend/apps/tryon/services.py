"""Live try-on sessions (docs/05 §2.6, docs/06, docs/07 F2) and the console's live settings / QA records.

Session status changes are conditional UPDATEs, so a repeated /rendered or /end can never commit or release usage
twice. Nothing about the camera picture reaches these functions — only counts, timings and reasons.
"""

from datetime import timedelta
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts import selectors as accounts
from apps.accounts.enums import ConsentPurpose
from apps.assets import selectors as assets
from apps.catalog import selectors as catalog
from apps.core.exceptions import DomainError
from apps.core.services import record_audit
from apps.core.subjects import Subject, subject_hash
from apps.subscriptions.features import TRYON_LIVE
from apps.subscriptions.services import usage

from .enums import DEVICE_CHECKS, AlignmentReason, DeviceClass, FailureReason, SessionStatus, Tier
from .models import AlignmentReport, DeviceCheck, LiveSettings, TryOnSession, default_anchor_points

S = SessionStatus
LIVE_MODES = ("LIVE_2D", "LIVE_3D")
CLOSED = (S.COMPLETED, S.ABANDONED, S.FAILED)


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _audit(action: str, target, actor, *, before=None, after=None, request=None) -> None:
    record_audit(action=action, target_type=target._meta.label_lower,
                 target_public_id=getattr(target, "public_id", str(target.pk)), actor=actor, before=before,
                 after=after, request=request)  # fmt: skip


# --- Live settings (console)


def settings_row() -> LiveSettings:
    return LiveSettings.objects.get_or_create(pk=1)[0]


INT_LIMITS = {
    "stable_frames": (3, 120),
    "fps_floor": (10, 60),
    "low_fps_seconds": (1, 30),
    "abandon_minutes": (5, 240),
}
DECIMAL_LIMITS = {
    "min_confidence": (Decimal("0.1"), Decimal("0.99")),
    "smoothing_min_cutoff": (Decimal("0.01"), Decimal("10")),
    "smoothing_beta": (Decimal("0"), Decimal("50")),
    "camera_fov_deg": (Decimal("30"), Decimal("120")),
    "finger_width_mm": (Decimal("8"), Decimal("40")),
    "earring_hide_yaw_deg": (Decimal("5"), Decimal("90")),
    "face_inset_mm": (Decimal("0"), Decimal("30")),
    "lens_opacity": (Decimal("0.05"), Decimal("1")),
    "lens_reflection": (Decimal("0"), Decimal("2")),
    "guide_min_face_share": (Decimal("0.02"), Decimal("0.9")),
    "guide_max_face_share": (Decimal("0.1"), Decimal("0.99")),
    "guide_centre_tolerance": (Decimal("0.05"), Decimal("0.5")),
    "guide_min_light": (Decimal("0"), Decimal("0.9")),
}
VECTOR_FIELDS = {"head_size_mm": 3, "head_centre_mm": 3, "wrist_size_mm": 2}
GARMENT_FIT_FIELDS = {
    "width": (0.8, 2.0),
    "length": (0.5, 2.0),
    "neck": (0.0, 0.6),
    "opacity": (0.3, 1.0),
    "tolerance": (5, 120),
    "visibility": (0.3, 0.99),
    "layer_max_px": (256, 2048),
}


def _vector(field: str, value, length: int, limit: float = 500.0) -> list[float]:
    try:
        numbers = [float(v) for v in value]
    except (TypeError, ValueError):
        raise _invalid(field) from None
    if len(numbers) != length or any(abs(v) > limit for v in numbers):
        raise _invalid(field)
    return numbers


def save_settings(*, data: dict, actor, request=None) -> LiveSettings:
    row = settings_row()
    before = {name: str(getattr(row, name)) for name in [*INT_LIMITS, *DECIMAL_LIMITS, *VECTOR_FIELDS, "garment_fit"]}
    for name, (low, high) in INT_LIMITS.items():
        value = int(data[name])
        if not low <= value <= high:
            raise _invalid(name, "out_of_range")
        setattr(row, name, value)
    for name, (low_d, high_d) in DECIMAL_LIMITS.items():
        number = Decimal(str(data[name]))
        if not low_d <= number <= high_d:
            raise _invalid(name, "out_of_range")
        setattr(row, name, number)
    for name, length in VECTOR_FIELDS.items():
        setattr(row, name, _vector(name, data[name], length))
    fit = {}
    submitted_fit = data.get("garment_fit")
    for name, (fit_low, fit_high) in GARMENT_FIT_FIELDS.items():
        if submitted_fit is None and name in row.garment_fit:
            fit_value = float(row.garment_fit[name])
        else:
            try:
                fit_value = float((submitted_fit or {})[name])
            except (KeyError, TypeError, ValueError):
                raise _invalid(f"garment_{name}") from None
        if not fit_low <= fit_value <= fit_high:
            raise _invalid(f"garment_{name}", "out_of_range")
        fit[name] = fit_value
    row.garment_fit = fit
    anchors = data.get("anchor_points") or {}
    row.anchor_points = {key: _vector(f"anchor_{key}", anchors.get(key, default), 3)
                         for key, default in default_anchor_points().items()}  # fmt: skip
    for name in ("face_model_url", "hand_model_url"):
        url = (data.get(name) or "").strip()
        if url and not url.startswith("https://"):
            raise _invalid(name, "https_required")
        setattr(row, name, url)
    row.updated_by = actor
    row.save()
    _audit("tryon.live_settings", row, actor, before=before,
           after={name: str(getattr(row, name)) for name in before}, request=request)  # fmt: skip
    return row


# --- Sessions (P7-T07)


def _session(subject: Subject, public_id: str) -> TryOnSession:
    session = TryOnSession.objects.filter(public_id=public_id, subject_type=subject.type, subject_id=subject.id).first()
    if session is None:
        raise DomainError("NOT_FOUND")
    return session


def start_session(*, subject: Subject, product_id: str, variant_id: str = "", device_class: str, tier: str = "",
                  idempotency_key: str, country: str | None) -> TryOnSession:  # fmt: skip
    """F2: consent CAMERA_LIVE + entitlement, then reserve one TRYON_LIVE."""
    key = f"{subject.type}:{subject.id}:{idempotency_key}"
    if existing := TryOnSession.objects.filter(idempotency_key=key).first():
        return existing
    if device_class not in DeviceClass.values:
        raise _invalid("device_class")
    if tier and tier not in Tier.values:
        raise _invalid("tier")
    product = catalog.public_products(country).filter(public_id=product_id).first()
    if product is None:
        raise DomainError("NOT_FOUND")
    variant = None
    if variant_id:
        variant = product.variants.filter(public_id=variant_id, is_active=True).first()
        if variant is None:
            raise _invalid("variant")
    asset = assets.asset_for_product(product)
    if (
        asset is None
        or asset.active_version is None
        or asset.mode not in LIVE_MODES
        or not assets.live_enabled(asset.kind)
    ):
        raise DomainError("UNSUPPORTED_PRODUCT")
    consent = accounts.current_consent(subject, ConsentPurpose.CAMERA_LIVE)
    policy = accounts.consent_policies().get(ConsentPurpose.CAMERA_LIVE)
    if consent is None or not consent.granted or consent.policy_version != policy:
        raise DomainError("CONSENT_REQUIRED", details={"purpose": ConsentPurpose.CAMERA_LIVE})
    try:
        return _create_session(subject, key, product, variant, asset, consent, device_class, tier)
    except IntegrityError:  # the same Idempotency-Key raced us: return the winner's session
        return TryOnSession.objects.get(idempotency_key=key)


def _create_session(subject, key, product, variant, asset, consent, device_class, tier) -> TryOnSession:
    with transaction.atomic():
        reservation = usage.reserve(subject=subject, feature=TRYON_LIVE, idempotency_key=f"tryon-live:{key}",
                                    reference=("tryon_session", ""), brand=product.brand,
                                    category=product.category)  # fmt: skip
        return TryOnSession.objects.create(
            subject_type=subject.type, subject_id=subject.id, product=product, variant=variant,
            asset_version=asset.active_version, kind=asset.kind, mode=asset.mode, device_class=device_class,
            tier=tier, consent=consent, reservation_id=reservation.reservation_id, idempotency_key=key,
        )  # fmt: skip


def mark_rendered(*, subject: Subject, session_id: str, startup_ms: int | None = None) -> TryOnSession:
    """First stable render → COMMIT, exactly once however often the client repeats it."""
    session = _session(subject, session_id)
    if startup_ms is not None and not 0 <= startup_ms <= 600_000:
        raise _invalid("startup_ms")
    moved = TryOnSession.objects.filter(pk=session.pk, status=S.STARTED).update(
        status=S.RENDERED, rendered_at=timezone.now(), startup_ms=startup_ms, updated_at=timezone.now()
    )
    if moved:
        usage.commit(reservation_id=session.reservation_id)
    elif session.status in CLOSED and session.rendered_at is None:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": session.status, "to": S.RENDERED})
    session.refresh_from_db()
    return session


def end_session(*, subject: Subject, session_id: str, status: str, failure_reason: str = "",
                avg_fps: Decimal | None = None) -> TryOnSession:  # fmt: skip
    """COMPLETED / ABANDONED / FAILED. Ending before the first render releases the reservation."""
    session = _session(subject, session_id)
    if status not in CLOSED:
        raise _invalid("status")
    if status == S.COMPLETED and session.status == S.STARTED:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": session.status, "to": status})
    if failure_reason and failure_reason not in FailureReason.values:
        raise _invalid("failure_reason")
    if status == S.FAILED and not failure_reason:
        raise _invalid("failure_reason", "required")
    if avg_fps is not None and not 0 <= avg_fps <= 240:
        raise _invalid("avg_fps")
    was_rendered = session.status == S.RENDERED
    moved = TryOnSession.objects.filter(pk=session.pk, status__in=[S.STARTED, S.RENDERED]).update(
        status=status, failure_reason=failure_reason if status == S.FAILED else "", avg_fps=avg_fps,
        ended_at=timezone.now(), updated_at=timezone.now(),
    )  # fmt: skip
    if moved and not was_rendered:
        usage.release(reservation_id=session.reservation_id, reason=failure_reason or status)
    session.refresh_from_db()
    return session


def abandon_stale(*, now=None) -> int:
    """Task `tryon.abandon_stale`: STARTED/RENDERED sessions older than the console's limit become ABANDONED."""
    cutoff = (now or timezone.now()) - timedelta(minutes=settings_row().abandon_minutes)
    count = 0
    for session in TryOnSession.objects.filter(status__in=[S.STARTED, S.RENDERED], started_at__lt=cutoff):
        moved = TryOnSession.objects.filter(pk=session.pk, status=session.status).update(
            status=S.ABANDONED, ended_at=timezone.now(), updated_at=timezone.now()
        )
        if moved and session.status == S.STARTED:
            usage.release(reservation_id=session.reservation_id, reason="abandoned")
        count += moved
    return count


def transfer_sessions(source: Subject, target: Subject) -> int:
    """Guest → user merge (docs/07 F4), registered in TryonConfig.ready()."""
    return TryOnSession.objects.filter(subject_type=source.type, subject_id=source.id).update(
        subject_type=target.type, subject_id=target.id
    )


# --- QA: device matrix and shopper alignment reports (P7-T11)


def save_device_check(*, version, device_class: str, device_name: str, results: dict, measured_fps,
                      notes: str, actor, request=None) -> DeviceCheck:  # fmt: skip
    if device_class not in DeviceClass.values:
        raise _invalid("device_class")
    if not (device_name := device_name.strip()[:80]):
        raise _invalid("device_name", "required")
    clean = {key: bool(results.get(key)) for key in DEVICE_CHECKS}
    fps = Decimal(str(measured_fps)) if measured_fps not in (None, "") else None
    if fps is not None and not 0 <= fps <= 240:
        raise _invalid("measured_fps")
    check = DeviceCheck.objects.create(asset_version=version, device_class=device_class, device_name=device_name,
                                       results=clean, measured_fps=fps, passed=all(clean.values()),
                                       notes=notes.strip(), checked_by=actor)  # fmt: skip
    _audit("tryon.device_check", version, actor, after={"device": device_name, "passed": check.passed},
           request=request)  # fmt: skip
    return check


def report_alignment(*, subject: Subject | None, asset_version_id: str, device_class: str,
                     reason: str) -> AlignmentReport:  # fmt: skip
    if device_class not in DeviceClass.values:
        raise _invalid("device_class")
    if reason not in AlignmentReason.values:
        raise _invalid("reason")
    version = assets.published_version(asset_version_id)
    if version is None:
        raise DomainError("NOT_FOUND")
    return AlignmentReport.objects.create(asset_version=version, device_class=device_class, reason=reason,
                                          subject_hash=subject_hash(subject))  # fmt: skip


def resolve_alignment(*, report: AlignmentReport, actor, request=None) -> AlignmentReport:
    if report.resolved_at is None:
        report.resolved_at, report.resolved_by = timezone.now(), actor
        report.save(update_fields=["resolved_at", "resolved_by", "updated_at"])
        _audit("tryon.alignment_resolved", report.asset_version, actor, request=request)
    return report


# --- Live 3D garments (ADR-038, P14) --------------------------------------------------------------------------------

GARMENT3D_LIMITS = {  # calibration bounds checked on every save (console)
    "fov_deg": (30.0, 90.0),
    "shoulder_reference": (0.2, 0.6),
    "torso_reference": (0.3, 0.8),
    "min_visibility": (0.1, 0.95),
    "arm_visibility": (0.1, 0.95),
    "hold_ms": (0.0, 5000.0),
    "exposure": (0.3, 2.0),
    "environment": (0.0, 2.0),
    "key_light": (0.0, 4.0),
    "ambient": (0.0, 2.0),
}
TEMPLATE_MAX_BYTES = 20 * 1024 * 1024
TEXTURE_MAX_BYTES = 15 * 1024 * 1024
TEXTURE_MAX_PX = 2048


def _public_put(key: str, data: bytes, content_type: str) -> None:
    from apps.core import storage

    storage.client().put_object(Bucket=storage.bucket_name("public-assets"), Key=key, Body=data,
                                ContentType=content_type)  # fmt: skip


def save_garment3d(*, enabled: bool, calibration: dict, template=None, actor, request=None) -> LiveSettings:
    """Switch, calibration and (optionally) a new rigged template GLB. The GLB is stored as-is: the asset pipeline's
    geometry clean-up would drop the skeleton, weights and morph targets the engine needs."""
    from apps.core import storage
    from apps.core.models import new_public_id

    row = settings_row()
    before = {"enabled": row.garment3d_enabled, "template": row.garment_template_key, "calibration": row.garment3d}
    values = {}
    for name, (low, high) in GARMENT3D_LIMITS.items():
        try:
            number = float(calibration.get(name, row.garment3d.get(name)))
        except (TypeError, ValueError):
            raise _invalid(f"garment3d_{name}") from None
        if not low <= number <= high:
            raise _invalid(f"garment3d_{name}", "out_of_range")
        values[name] = number
    if template is not None:
        if template.size > TEMPLATE_MAX_BYTES:
            raise _invalid("garment_template", "too_large")
        data = template.read()
        if not data.startswith(b"glTF"):
            raise _invalid("garment_template", "not_glb")
        key = storage.object_key("public-assets", new_public_id("gtm"), "glb")
        _public_put(key, data, "model/gltf-binary")
        row.garment_template_key = key
    if enabled and not row.garment_template_key:
        raise _invalid("garment_template", "required")
    row.garment3d_enabled, row.garment3d, row.updated_by = enabled, values, actor
    row.save()
    after = {"enabled": enabled, "template": row.garment_template_key, "calibration": values}
    _audit("tryon.garment3d_settings", row, actor, before=before, after=after, request=request)
    return row


def upload_garment_texture(*, product, variant=None, image, actor, request=None):
    """A product's texture atlas (front/back/sleeves, see infra/scripts/blender/photo_texture.py). Re-encoded to JPEG
    ≤ 2048 px without metadata; starts as DRAFT until a reviewer publishes it."""
    import io

    from PIL import Image, UnidentifiedImageError

    from apps.core import storage

    from .models import GarmentTexture

    if image.size > TEXTURE_MAX_BYTES:
        raise _invalid("garment_texture", "too_large")
    try:
        picture = Image.open(image)
        picture.load()
    except (UnidentifiedImageError, OSError):
        raise _invalid("garment_texture", "not_image") from None
    if picture.format not in ("PNG", "JPEG", "WEBP"):
        raise _invalid("garment_texture", "not_image")
    rgb = picture.convert("RGB")
    rgb.thumbnail((TEXTURE_MAX_PX, TEXTURE_MAX_PX))
    out = io.BytesIO()
    rgb.save(out, "JPEG", quality=90)
    texture = GarmentTexture(product=product, variant=variant, uploaded_by=actor, image_key="")
    texture.save()
    texture.image_key = storage.object_key("public-assets", texture.public_id, "jpg")
    _public_put(texture.image_key, out.getvalue(), "image/jpeg")
    texture.save(update_fields=["image_key", "updated_at"])
    _audit("tryon.garment_texture_uploaded", texture, actor, after={"product": product.public_id}, request=request)
    return texture


def set_garment_texture_status(*, texture, status: str, actor, request=None):
    from .enums import GarmentTextureStatus

    if status not in GarmentTextureStatus.values:
        raise _invalid("status", "invalid_choice")
    before = texture.status
    if status == GarmentTextureStatus.PUBLISHED:  # one published texture per product colour
        texture.product.garment_textures.filter(variant=texture.variant, status=status).exclude(pk=texture.pk).update(
            status=GarmentTextureStatus.DRAFT
        )
    texture.status = status
    texture.save(update_fields=["status", "updated_at"])
    _audit("tryon.garment_texture_status", texture, actor, before={"status": before}, after={"status": status},
           request=request)  # fmt: skip
    return texture


# --- Hosted photo try-on APIs (ADR-039) -----------------------------------------------------------------------------

FLUX_HOSTS = ("https://api.bfl.ai", "https://api.eu.bfl.ai", "https://api.us.bfl.ai")
AI_PROVIDER_DEFAULTS: dict[str, dict] = {
    "OPENAI": {"model": "gpt-image-2.6-flare", "options": {"quality": "medium", "size": "auto"}, "cost": "0.0500"},
    "FLUX_VTO": {
        "model": "vto-v2",
        "cost": "0.0400",
        "options": {"host": FLUX_HOSTS[0], "safety_tolerance": 2},
        "prompt": "The person of image 1, maintaining exactly their face and pose, wearing the {garment_type} "
        "of image 2.",
    },  # fmt: skip
    "FASHN": {
        "model": "tryon-max",
        "options": {"generation_mode": "balanced", "resolution": "1k"},
        "prompt": "",
        "cost": "0.0750",
    },
}  # cost: USD per picture from each provider's price page (ADR-040), editable in the console
AI_PROVIDER_OPTIONS: dict[str, dict[str, tuple[str, ...]]] = {  # allowed values per option (console selects)
    "OPENAI": {"quality": ("low", "medium", "high"), "size": ("auto", "1024x1024", "1024x1536", "1536x1024")},
    "FLUX_VTO": {"host": FLUX_HOSTS, "safety_tolerance": ("0", "1", "2", "3", "4", "5")},
    "FASHN": {"generation_mode": ("fast", "balanced", "quality"), "resolution": ("1k", "2k", "4k")},
}


def ai_provider(kind: str):
    """The console row for one hosted API, created with its documented defaults on first use."""
    from .enums import AiProviderKind
    from .models import AiProvider, default_gemini_prompt

    if kind not in AiProviderKind.values:
        raise _invalid("kind", "invalid_choice")
    defaults = AI_PROVIDER_DEFAULTS[kind]
    row, _ = AiProvider.objects.get_or_create(kind=kind, defaults={
        "model": defaults["model"], "options": defaults["options"], "cost_per_image": Decimal(defaults["cost"]),
        "prompt": defaults.get("prompt", default_gemini_prompt()),
    })  # fmt: skip
    return row


def save_ai_provider(*, kind: str, data: dict, actor, request=None):
    """Model id, prompt, timeout and options; a new key is stored encrypted and never audited (ADR-031)."""
    from apps.core import crypto

    row = ai_provider(kind)
    before = {
        "model": row.model,
        "timeout": row.timeout_seconds,
        "options": row.options,
        "has_key": row.has_key,
        "cost_per_image": str(row.cost_per_image),
    }
    model = str(data.get("model", "")).strip()
    if not model or len(model) > 80 or not model.replace("-", "").replace(".", "").replace("_", "").isalnum():
        raise _invalid("model")
    try:
        timeout = int(data.get("timeout_seconds", row.timeout_seconds))
    except (TypeError, ValueError):
        raise _invalid("timeout_seconds") from None
    if not 10 <= timeout <= 600:
        raise _invalid("timeout_seconds", "out_of_range")
    try:
        cost = Decimal(str(data.get("cost_per_image", row.cost_per_image)).strip())
    except InvalidOperation:
        raise _invalid("cost_per_image") from None
    if not Decimal("0") <= cost <= Decimal("10"):
        raise _invalid("cost_per_image", "out_of_range")
    options = {}
    for name, allowed in AI_PROVIDER_OPTIONS[kind].items():
        value = str(data.get(name, row.options.get(name, allowed[0])))
        if value not in allowed:
            raise _invalid(name, "invalid_choice")
        options[name] = int(value) if value.isdigit() else value
    prompt = str(data.get("prompt", row.prompt)).strip()
    if kind != "FASHN" and not prompt:  # FASHN works without a prompt
        raise _invalid("prompt")
    if key := str(data.get("api_key", "")).strip():
        row.api_key_encrypted = crypto.encrypt(key)
    if data.get("clear_key"):
        row.api_key_encrypted = ""
    row.model, row.prompt, row.timeout_seconds, row.options, row.updated_by = model, prompt, timeout, options, actor
    row.cost_per_image = cost
    row.save()
    after = {
        "model": model,
        "timeout": timeout,
        "options": options,
        "has_key": row.has_key,
        "cost_per_image": str(cost),
    }
    _audit("tryon.ai_provider", row, actor, before=before, after=after, request=request)
    return row
