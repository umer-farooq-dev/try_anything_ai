"""Photo try-on (Phase 8, ADR-014, docs/07 F3): upload → validation → job on our GPU server → private result.

The shopper's photo goes straight from the browser to the private bucket with a signed PUT; the server only checks
and re-encodes it. Results are private and reached only through 5-minute signed links by their owner. Job status
changes are conditional UPDATEs, so a repeated task never commits or releases usage twice (docs/06 "VTON job").
"""

import hashlib
import io
from collections.abc import Callable
from datetime import timedelta
from decimal import Decimal

import structlog
import waffle
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.db.models import Avg, Count, Sum
from django.utils import timezone
from PIL import Image, ImageOps

from apps.accounts import selectors as accounts
from apps.accounts.enums import ConsentPurpose
from apps.assets import services as assets
from apps.catalog import selectors as catalog
from apps.core import crypto, malware, people, storage
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.models import new_public_id
from apps.core.services import record_audit
from apps.core.subjects import Subject
from apps.subscriptions.features import PRIORITY_QUEUE, TRYON_PHOTO
from apps.subscriptions.services import entitlements, usage

from .enums import UPLOAD_TYPES, JobError, JobStatus, PhotoViews, RejectReason, ResultAction, UploadStatus
from .models import TryOnJob, TryOnResult, VtonSettings, VtonUpload
from .providers.base import InferenceError, InferenceProvider, StorageRef
from .providers.gemini import GeminiProvider
from .providers.hosted import FashnProvider, FluxVtoProvider, OpenAIImageProvider
from .providers.test_mode import TestModeProvider

logger = structlog.get_logger(__name__)
SWITCH = "vton_enabled"  # docs/13 §8
U, J = UploadStatus, JobStatus
UPLOADS, RESULTS = "private-uploads", "private-results"
RETRYABLE = {JobError.TIMEOUT, JobError.PROVIDER_DOWN}
RELEASE_ON = {JobError.MODEL_ERROR, JobError.TIMEOUT, JobError.PROVIDER_DOWN, JobError.INVALID_INPUT,
              JobError.UNSUPPORTED_POSE, JobError.POLICY, JobError.UNSUPPORTED_GARMENT}  # fmt: skip # docs/06
PROGRESS = {J.QUEUED: 5, J.RUNNING: 50, J.POSTPROCESSING: 90, J.SUCCEEDED: 100}
MAGIC = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/webp": (b"RIFF",)}


def settings_row() -> VtonSettings:
    return VtonSettings.objects.get_or_create(pk=1)[0]


HOSTED: dict[str, Callable[..., InferenceProvider]] = {
    "OPENAI": OpenAIImageProvider,
    "FLUX_VTO": FluxVtoProvider,
    "FASHN": FashnProvider,
}


BACK_PROVIDERS = {"GEMINI", "OPENAI"}  # ADR-040: generative image edits that can show the person from behind


def provider_for(row: VtonSettings, prompt: str = "") -> InferenceProvider:
    """Photo try-on runs on the provider chosen in the console: Google Gemini, or our gpu_service (assets.provider).
    `prompt` replaces the provider's own prompt (the back picture, ADR-040)."""
    if row.provider == "GEMINI":
        return GeminiProvider(api_key=crypto.decrypt(row.gemini_api_key_encrypted) if row.has_gemini_key else "",
                              model=row.gemini_model, prompt=prompt or row.gemini_prompt,
                              timeout=row.gemini_timeout_seconds)  # fmt: skip
    if row.provider in HOSTED:  # ADR-039: OpenAI, FLUX VTO, FASHN (System settings → AI providers)
        from .services import ai_provider

        api = ai_provider(row.provider)
        return HOSTED[row.provider](api_key=crypto.decrypt(api.api_key_encrypted) if api.has_key else "",
                                    model=api.model, prompt=prompt or api.prompt, timeout=api.timeout_seconds,
                                    options=api.options)  # fmt: skip
    return assets.provider()


def _invalid(field: str, code: str = "invalid") -> DomainError:
    return DomainError("VALIDATION_ERROR", fields={field: [code]})


def _owned(subject: Subject) -> dict:
    return {"subject_type": subject.type, "subject_id": subject.id}


# Who sees the shopper's photo for each provider (ADR-040 consent line); our own GPU server is not "outside".
EXTERNAL = {"GEMINI": "Google (Gemini)", "OPENAI": "OpenAI", "FLUX_VTO": "Black Forest Labs", "FASHN": "FASHN AI"}


def is_staff(subject: Subject | None) -> bool:
    if subject is None or subject.type != SubjectType.USER:
        return False
    return get_user_model().objects.filter(pk=subject.id, is_staff=True, is_active=True).exists()


def test_mode_for(subject: Subject | None, row: VtonSettings | None = None) -> bool:
    """ADR-040: staff accounts get free test pictures (no AI call) while test mode is on; shoppers never do."""
    return (row or settings_row()).test_mode and is_staff(subject)


def enabled_for(subject: Subject | None) -> bool:
    return waffle.switch_is_active(SWITCH) or test_mode_for(subject)


def require_enabled(subject: Subject | None = None) -> None:
    if not enabled_for(subject):
        raise DomainError("FEATURE_DISABLED", details={"feature": SWITCH})


def cost_per_image(row: VtonSettings) -> Decimal | None:
    """USD per picture for a hosted API (console value); None for our own GPU server (priced per GPU second)."""
    if row.provider == "GEMINI":
        return row.gemini_cost_per_image
    if row.provider in HOSTED:
        from .services import ai_provider

        return ai_provider(row.provider).cost_per_image
    return None


def hosted_model(row: VtonSettings) -> str:
    """The model id a hosted provider reports (with version "api"); "" for our GPU server, which reports its own."""
    if row.provider == "GEMINI":
        return row.gemini_model
    if row.provider in HOSTED:
        from .services import ai_provider

        return ai_provider(row.provider).model
    return ""


def licence_ready(row: VtonSettings) -> bool:
    """The chosen hosted model is the active, commercially cleared VTON entry in AI model licences."""
    model = hosted_model(row)
    return not model or assets.licence_block("VTON", model, "api", "") == ""


def makes_back(row: VtonSettings) -> bool:
    """ADR-040: "Front and back" is chosen and the provider can show a person from behind (Gemini, OpenAI)."""
    return row.views == PhotoViews.FRONT_BACK and row.provider in BACK_PROVIDERS


def expected_job_cost(row: VtonSettings) -> Decimal:
    per_image = cost_per_image(row)
    if per_image is None:
        return row.expected_gpu_seconds * row.gpu_price_per_second
    return per_image * (2 if makes_back(row) else 1)


def _delete_object(purpose: str, key: str) -> None:
    if key:
        storage.client().delete_object(Bucket=storage.bucket_name(purpose), Key=key)


# --- Uploads (P8-T02)


def create_upload(*, subject: Subject, content_type: str, size: int, reuse_allowed: bool) -> tuple[VtonUpload, dict]:
    """→ (upload, signed PUT {url, headers}) bound to exactly this type and size."""
    require_enabled(subject)
    row = settings_row()
    if content_type not in UPLOAD_TYPES:
        raise _invalid("content_type", "unsupported")
    if not 0 < size <= row.max_upload_mb * 1024 * 1024:
        raise _invalid("bytes", "too_large")
    consent = accounts.current_consent(subject, ConsentPurpose.PHOTO_UPLOAD)
    policies = accounts.consent_policies()
    if consent is None or not consent.granted or consent.policy_version != policies.get(ConsentPurpose.PHOTO_UPLOAD):
        raise DomainError("CONSENT_REQUIRED", details={"purpose": ConsentPurpose.PHOTO_UPLOAD})
    if reuse_allowed:
        reuse = accounts.current_consent(subject, ConsentPurpose.PHOTO_REUSE)
        if reuse is None or not reuse.granted or reuse.policy_version != policies.get(ConsentPurpose.PHOTO_REUSE):
            raise DomainError("CONSENT_REQUIRED", details={"purpose": ConsentPurpose.PHOTO_REUSE})
    now = timezone.now()
    expires = now + (timedelta(days=row.reuse_ttl_days) if reuse_allowed else timedelta(hours=row.upload_ttl_hours))
    upload = VtonUpload(**_owned(subject), content_type=content_type, bytes=size, consent=consent,
                        reuse_allowed=reuse_allowed, expires_at=expires)  # fmt: skip
    upload.public_id = new_public_id(VtonUpload.PUBLIC_ID_PREFIX)
    upload.object_key = storage.object_key(UPLOADS, upload.public_id, UPLOAD_TYPES[content_type])
    upload.save()
    return upload, storage.signed_put(UPLOADS, upload.object_key, content_type=content_type, content_length=size)


def own_upload(subject: Subject, upload_id: str) -> VtonUpload:
    upload = VtonUpload.objects.filter(**_owned(subject), public_id=upload_id).exclude(status=U.DELETED).first()
    if upload is None:
        raise DomainError("NOT_FOUND")  # someone else's upload: never reveal it exists
    return upload


def complete_upload(*, subject: Subject, upload_id: str) -> VtonUpload:
    """The browser finished its PUT: check the object is there, then validate it in the background."""
    upload = own_upload(subject, upload_id)
    if upload.status != U.PENDING_UPLOAD:
        return upload  # repeated /complete
    try:
        head = storage.client().head_object(Bucket=storage.bucket_name(UPLOADS), Key=upload.object_key)
    except Exception:  # noqa: BLE001 - boto raises ClientError for a missing object
        raise _invalid("upload", "not_uploaded") from None
    if head.get("ContentLength", 0) > settings_row().max_upload_mb * 1024 * 1024:
        _reject(upload, RejectReason.TOO_LARGE)
        return upload
    if VtonUpload.objects.filter(pk=upload.pk, status=U.PENDING_UPLOAD).update(status=U.UPLOADED,
                                                                               updated_at=timezone.now()):  # fmt: skip
        from .tasks import validate_upload

        pk = upload.pk
        transaction.on_commit(lambda: validate_upload.delay(pk))
    upload.refresh_from_db()
    return upload


def _reject(upload: VtonUpload, reason: str) -> None:
    _delete_object(UPLOADS, upload.object_key)
    VtonUpload.objects.filter(pk=upload.pk).update(status=U.REJECTED, reject_reason=reason, updated_at=timezone.now())
    logger.info("vton.upload_rejected", upload=upload.public_id, reason=reason)


def validate_upload(upload_pk: int) -> VtonUpload:
    """docs/09 §2: magic bytes match the declared type, Pillow decode within pixel limits, size, ClamAV, exactly one
    person; then EXIF is dropped and the picture re-encoded as JPEG in place."""
    upload = VtonUpload.objects.get(pk=upload_pk)
    if upload.status != U.UPLOADED:
        return upload
    row = settings_row()
    data = storage.client().get_object(Bucket=storage.bucket_name(UPLOADS), Key=upload.object_key)["Body"].read()
    reason = _check(data, upload.content_type, row)
    if reason:
        _reject(upload, reason)
        upload.refresh_from_db()
        return upload
    image = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=90)  # a fresh file: no EXIF, no trailing payload
    clean = out.getvalue()
    key = upload.object_key.rsplit(".", 1)[0] + ".jpg"
    retention = "long" if upload.reuse_allowed else "short"  # the bucket's 24 h backstop applies to "short"
    storage.client().put_object(Bucket=storage.bucket_name(UPLOADS), Key=key, Body=clean, ContentType="image/jpeg",
                                Tagging=f"retention={retention}")  # fmt: skip
    if key != upload.object_key:
        _delete_object(UPLOADS, upload.object_key)
    VtonUpload.objects.filter(pk=upload.pk, status=U.UPLOADED).update(
        status=U.VALIDATED, object_key=key, content_type="image/jpeg", bytes=len(clean),
        sha256=hashlib.sha256(clean).hexdigest(), width=image.width, height=image.height, updated_at=timezone.now(),
    )  # fmt: skip
    upload.refresh_from_db()
    return upload


def _check(data: bytes, content_type: str, row: VtonSettings) -> str:
    if not any(data.startswith(prefix) for prefix in MAGIC[content_type]) or (
        content_type == "image/webp" and data[8:12] != b"WEBP"
    ):
        return RejectReason.BAD_TYPE
    if len(data) > row.max_upload_mb * 1024 * 1024:
        return RejectReason.TOO_LARGE
    try:
        with Image.open(io.BytesIO(data)) as probe:
            if probe.width * probe.height > row.max_pixels:
                return RejectReason.TOO_LARGE  # checked before decoding: no decompression bomb
            if probe.format not in ("JPEG", "PNG", "WEBP"):
                return RejectReason.BAD_TYPE
            probe.load()
            if min(probe.size) < row.min_side_px:
                return RejectReason.TOO_SMALL
            picture = probe.convert("RGB")
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError):
        return RejectReason.BAD_TYPE
    if malware.infected(data):
        return RejectReason.MALWARE
    count = people.count_people(picture)
    if count == 0:
        return RejectReason.NO_PERSON
    if count > 1:
        return RejectReason.MULTIPLE_PEOPLE
    return ""


def delete_upload(*, subject: Subject, upload_id: str) -> None:
    """The shopper deletes their photo: the object, every result made from it, and any job still waiting."""
    upload = own_upload(subject, upload_id)
    _remove_upload(upload)


def _remove_upload(upload: VtonUpload) -> None:
    for result in upload.results.filter(deleted_at=None):
        _remove_result(result, ResultAction.DELETED)
    for job in upload.jobs.filter(status__in=[J.QUEUED, J.RUNNING]):
        _finish(job, J.CANCELED)
    _delete_object(UPLOADS, upload.object_key)
    VtonUpload.objects.filter(pk=upload.pk).update(status=U.DELETED, deleted_at=timezone.now(),
                                                   updated_at=timezone.now())  # fmt: skip


# --- Jobs (P8-T04/T05/T06/T07)


def _queue_wait_seconds(row: VtonSettings) -> float:
    waiting = TryOnJob.objects.filter(status__in=[J.QUEUED, J.RUNNING]).count()
    return waiting * float(row.expected_gpu_seconds)


def _spent_today() -> Decimal:
    start = timezone.now().replace(hour=0, minute=0, second=0, microsecond=0)
    total = TryOnJob.objects.filter(finished_at__gte=start).aggregate(s=Sum("cost_estimate_amount"))["s"]
    return total or Decimal("0")


def _over_cap(row: VtonSettings) -> bool:
    """ADR-040: today's spend plus the jobs still running plus this one must stay within the daily cap."""
    if row.daily_gpu_spend_cap <= 0:
        return False
    waiting = TryOnJob.objects.filter(status__in=[J.QUEUED, J.RUNNING]).exclude(provider=TestModeProvider.name)
    estimate = expected_job_cost(row)
    return _spent_today() + (waiting.count() + 1) * estimate > row.daily_gpu_spend_cap


def _admit(subject: Subject, row: VtonSettings) -> int:
    """docs/10 §5 admission control → the job priority (10 for plans with PRIORITY_QUEUE)."""
    priority = 10 if entitlements.decide(subject=subject, feature=PRIORITY_QUEUE).allowed else 0
    if priority:
        return priority
    busy = _queue_wait_seconds(row) > row.queue_wait_limit_seconds
    over_cap = _over_cap(row)
    if busy or over_cap:
        reason = "busy" if busy else "daily_cap"
        raise DomainError(
            "FEATURE_DISABLED", details={"reason": reason, "retry_after_seconds": row.queue_wait_limit_seconds}
        )
    return priority


def create_job(*, subject: Subject, upload_id: str, product_id: str, variant_id: str, idempotency_key: str,
               country: str | None) -> TryOnJob:  # fmt: skip
    require_enabled(subject)
    key = f"{subject.type}:{subject.id}:{idempotency_key}"
    if existing := TryOnJob.objects.filter(idempotency_key=key).first():
        return existing
    upload = own_upload(subject, upload_id)
    if upload.expires_at <= timezone.now():
        raise DomainError("EXPIRED", details={"upload": upload.public_id})
    if upload.status != U.VALIDATED:
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": upload.status, "to": "JOB"})
    product = catalog.public_products(country).filter(public_id=product_id).first()
    if product is None:
        raise DomainError("NOT_FOUND")
    variant = next((v for v in product.variants.all() if v.public_id == variant_id), None)
    if variant is None:
        raise _invalid("variant", "not_found")
    if product.category.garment_type == "NONE":
        raise DomainError("UNSUPPORTED_GARMENT", details={"garment_type": "NONE"})
    cached = TryOnResult.objects.filter(upload=upload, variant=variant, deleted_at=None,
                                        expires_at__gt=timezone.now()).select_related("job").first()  # fmt: skip
    if cached is not None:
        return cached.job  # colour switch back to a colour already made: no charge, no ledger entry
    garment = catalog.garment_media(product, variant)
    if garment is None or not assets.transform_allowed(product):
        raise DomainError("UNSUPPORTED_GARMENT", details={"reason": "no_garment_image" if garment is None
                                                          else "rights"})  # fmt: skip
    row = settings_row()
    test = test_mode_for(subject, row)  # free staff test: no admission control, no usage, no AI call
    priority = 10 if test else _admit(subject, row)
    try:
        with transaction.atomic():
            reservation = None if test else usage.reserve(
                subject=subject, feature=TRYON_PHOTO, idempotency_key=f"vton:{key}", reference=("tryon_job", ""),
                brand=product.brand, category=product.category,
            )  # fmt: skip
            job = TryOnJob.objects.create(
                **_owned(subject), upload=upload, product=product, variant=variant, garment_media=garment,
                garment_type=product.category.garment_type, priority=priority, idempotency_key=key,
                reservation_id=reservation.reservation_id if reservation else "", progress=PROGRESS[J.QUEUED],
                provider=TestModeProvider.name if test else "",
            )  # fmt: skip
    except IntegrityError:  # the same Idempotency-Key raced us
        return TryOnJob.objects.get(idempotency_key=key)
    _enqueue(job)
    return job


def _enqueue(job: TryOnJob, countdown: int = 0) -> None:
    from .tasks import run_vton_job

    pk = job.pk
    broker_priority = 0 if job.priority >= 10 else 6  # Redis broker: a lower number is served first
    transaction.on_commit(lambda: run_vton_job.apply_async((pk,), priority=broker_priority, countdown=countdown))


def own_job(subject: Subject, job_id: str) -> TryOnJob:
    job = TryOnJob.objects.filter(**_owned(subject), public_id=job_id).select_related("upload", "variant").first()
    if job is None:
        raise DomainError("NOT_FOUND")
    return job


def switch_variant(*, subject: Subject, job_id: str, variant_id: str, idempotency_key: str,
                   country: str | None) -> TryOnJob:  # fmt: skip
    """P8-T07 colour switch: a new job on the same photo with another variant (same rules, cached when made)."""
    job = own_job(subject, job_id)
    return create_job(subject=subject, upload_id=job.upload.public_id, product_id=job.product.public_id,
                      variant_id=variant_id, idempotency_key=idempotency_key, country=country)  # fmt: skip


def cancel_job(*, subject: Subject, job_id: str) -> TryOnJob:
    job = own_job(subject, job_id)
    if job.status not in (J.QUEUED, J.RUNNING):
        raise DomainError("INVALID_STATE_TRANSITION", details={"from": job.status, "to": J.CANCELED})
    _finish(job, J.CANCELED)
    job.refresh_from_db()
    return job


def _finish(job: TryOnJob, status: str, error: str = "") -> bool:
    """QUEUED/RUNNING/POSTPROCESSING → FAILED or CANCELED once, releasing the reservation."""
    moved = TryOnJob.objects.filter(pk=job.pk, status__in=[J.QUEUED, J.RUNNING, J.POSTPROCESSING]).update(
        status=status, error_code=error, finished_at=timezone.now(), progress=0, updated_at=timezone.now()
    )
    if moved and job.reservation_id and (status == J.CANCELED or error in RELEASE_ON):
        usage.release(reservation_id=job.reservation_id, reason=error or status.lower())
    return bool(moved)


def run_job(job_pk: int) -> TryOnJob:
    """The gpu-vton task: QUEUED → RUNNING → POSTPROCESSING → SUCCEEDED; TIMEOUT / PROVIDER_DOWN go back to the
    queue until `max_attempts`, then FAILED (usage released)."""
    job = TryOnJob.objects.select_related("upload", "garment_media", "variant", "product").get(pk=job_pk)
    now = timezone.now()
    if not TryOnJob.objects.filter(pk=job.pk, status=J.QUEUED).update(
        status=J.RUNNING, attempts=job.attempts + 1, started_at=now, progress=PROGRESS[J.RUNNING], updated_at=now
    ):
        return job  # canceled, or another worker has it
    job.refresh_from_db()
    row = settings_row()
    if job.upload.status != U.VALIDATED or job.upload.expires_at <= now:
        _finish(job, J.FAILED, JobError.INVALID_INPUT)
        return job
    test = job.provider == TestModeProvider.name
    person = StorageRef(UPLOADS, job.upload.object_key, "image/jpeg")
    made: list[StorageRef] = []
    seconds = Decimal("0")
    try:
        if not test and assets.active_model("VTON") is None:
            raise InferenceError("LICENCE_BLOCKED", "no VTON model cleared for commercial use")
        pictures = _pictures(job, row, test)
        for output, garment, prompt, label in pictures:
            provider = TestModeProvider(label=label) if test else provider_for(row, prompt)
            try:
                result = provider.vton(person=person, garment=garment, garment_type=job.garment_type, output=output)
                if not test and (reason := assets.licence_block("VTON", result.model, result.model_version,
                                                                result.checksum)):  # fmt: skip
                    raise InferenceError("LICENCE_BLOCKED", reason)
            except InferenceError:
                if not made:
                    raise
                _delete_object(RESULTS, output.key)  # the back is an extra: keep the front
                logger.warning("vton.back_picture_failed", job=job.public_id)
                break
            made.append(output)
            seconds += Decimal(str(result.gpu_seconds))
    except InferenceError as error:
        front = StorageRef(RESULTS, _result_key(job, "FRONT"), "image/jpeg")
        for output in [front, StorageRef(RESULTS, _result_key(job, "BACK"), "image/jpeg")]:
            _delete_object(RESULTS, output.key)
        return _failed(job, error, row, front)
    version = f"{result.model}@{result.model_version}" if made else ""
    TryOnJob.objects.filter(pk=job.pk).update(provider=provider.name, model_version=version, gpu_seconds=seconds)
    if not TryOnJob.objects.filter(pk=job.pk, status=J.RUNNING).update(status=J.POSTPROCESSING,
                                                                      progress=PROGRESS[J.POSTPROCESSING]):  # fmt: skip
        for output in made:
            _delete_object(RESULTS, output.key)  # canceled while the pictures were made
        return job
    per_image = cost_per_image(row)
    if test:
        cost = Decimal("0")
    elif per_image is None:
        cost = seconds * row.gpu_price_per_second
    else:
        cost = per_image * len(made)
    return _store_result(job, made, cost, row)


def _result_key(job: TryOnJob, view: str) -> str:
    return storage.object_key(RESULTS, f"{job.public_id}-result{'' if view == 'FRONT' else '-back'}", "jpg")


def _pictures(job: TryOnJob, row: VtonSettings, test: bool) -> list[tuple[StorageRef, StorageRef, str, str]]:
    """ADR-040 → [(output, garment picture, prompt override, test label)]: the front, then the back when chosen. The
    back uses the brand's own back photo when the product has one, else the front photo and the "show the back"
    prompt."""
    front = assets.media_ref(job.garment_media, f"{job.public_id}-garment")
    out = [(StorageRef(RESULTS, _result_key(job, "FRONT"), "image/jpeg"), front, "", "FRONT")]
    if not (makes_back(row) or (test and row.views == PhotoViews.FRONT_BACK)):
        return out
    back_media = catalog.garment_media(job.product, job.variant, view="BACK")
    back_out = StorageRef(RESULTS, _result_key(job, "BACK"), "image/jpeg")
    if back_media is not None:
        back = assets.media_ref(back_media, f"{job.public_id}-garment-back")
        out.append((back_out, back, row.back_prompt, "BACK - brand back photo"))
    else:
        out.append((back_out, front, row.back_guess_prompt, "BACK - AI shows the back"))
    return out


def _failed(job: TryOnJob, error: InferenceError, row: VtonSettings, output: StorageRef) -> TryOnJob:
    code = {"LICENCE_BLOCKED": JobError.POLICY}.get(error.code, error.code)
    code = code if code in JobError.values else JobError.MODEL_ERROR
    _delete_object(RESULTS, output.key)
    logger.warning("vton.job_error", job=job.public_id, code=code, attempt=job.attempts)
    if code in RETRYABLE and job.attempts < row.max_attempts:
        TryOnJob.objects.filter(pk=job.pk, status=J.RUNNING).update(status=J.QUEUED, progress=PROGRESS[J.QUEUED],
                                                                    error_code=code)  # fmt: skip
        _enqueue(job, countdown=min(60, 5 * job.attempts))
    else:
        _finish(job, J.FAILED, code)
    job.refresh_from_db()
    return job


def _picture_size(key: str) -> tuple[int, int] | None:
    try:
        data = storage.client().get_object(Bucket=storage.bucket_name(RESULTS), Key=key)["Body"].read()
        with Image.open(io.BytesIO(data)) as image:
            image.load()
            return image.size
    except Exception:  # noqa: BLE001 - a missing or broken result is a model error
        return None


def _store_result(job: TryOnJob, outputs: list[StorageRef], cost: Decimal, row: VtonSettings) -> TryOnJob:
    sizes = [_picture_size(output.key) for output in outputs]
    good = [output.key for output, size in zip(outputs, sizes, strict=True) if size]
    for output, size in zip(outputs, sizes, strict=True):
        if not size:
            _delete_object(RESULTS, output.key)
    if not sizes or not sizes[0]:
        for key in good:
            _delete_object(RESULTS, key)
        _finish(job, J.FAILED, JobError.MODEL_ERROR)
        job.refresh_from_db()
        return job
    width, height = sizes[0]
    with transaction.atomic():
        TryOnResult.objects.filter(upload=job.upload, variant=job.variant, deleted_at=None).update(
            deleted_at=timezone.now()
        )  # a newer result for the same colour replaces the old one
        expires = timezone.now() + timedelta(days=row.result_ttl_days)
        TryOnResult.objects.create(
            job=job,
            upload=job.upload,
            variant=job.variant,
            object_key=good[0],
            extra_keys=good[1:],
            width=width,
            height=height,
            expires_at=expires,
        )
        TryOnJob.objects.filter(pk=job.pk).update(
            status=J.SUCCEEDED, progress=PROGRESS[J.SUCCEEDED], finished_at=timezone.now(), error_code="",
            cost_estimate_amount=cost, cost_estimate_currency=row.cost_currency,
        )  # fmt: skip
        if job.reservation_id:  # staff test jobs reserve nothing
            usage.commit(reservation_id=job.reservation_id)
    job.refresh_from_db()
    return job


def result_url(result: TryOnResult) -> str:
    return storage.signed_get(RESULTS, result.object_key)


def result_urls(result: TryOnResult) -> list[str]:
    """Every picture of the try-on (ADR-040): the front, then the back if made; each a 5-minute signed link."""
    return [storage.signed_get(RESULTS, key) for key in [result.object_key, *result.extra_keys]]


def result_views(result: TryOnResult) -> list[str]:
    return [PhotoViews.FRONT.value, *["BACK" for _ in result.extra_keys]]


def live_result(job: TryOnJob) -> TryOnResult | None:
    result = getattr(job, "result", None)
    if result is None or result.deleted_at is not None or result.expires_at <= timezone.now():
        return None
    return result


def _remove_result(result: TryOnResult, action: str) -> None:
    for key in [result.object_key, *result.extra_keys]:
        _delete_object(RESULTS, key)
    TryOnResult.objects.filter(pk=result.pk).update(deleted_at=timezone.now(), user_action=action)
    TryOnJob.objects.filter(pk=result.job_id, status=J.SUCCEEDED).update(status=J.EXPIRED, progress=0)


def delete_result(*, subject: Subject, result_id: str) -> None:
    result = TryOnResult.objects.filter(public_id=result_id, deleted_at=None, job__subject_type=subject.type,
                                        job__subject_id=subject.id).first()  # fmt: skip
    if result is None:
        raise DomainError("NOT_FOUND")
    _remove_result(result, ResultAction.DELETED)


# --- Retention (P8-T08) and guest → user merge


def expire(*, now=None) -> dict[str, int]:
    """Beat (hourly): expired photos and results are deleted from storage."""
    now = now or timezone.now()
    uploads = VtonUpload.objects.filter(expires_at__lte=now).exclude(status=U.DELETED)
    results = TryOnResult.objects.filter(expires_at__lte=now, deleted_at=None)
    counts = {"uploads": 0, "results": 0}
    for result in results:
        _remove_result(result, ResultAction.NONE)
        counts["results"] += 1
    for upload in uploads:
        _remove_upload(upload)
        counts["uploads"] += 1
    if any(counts.values()):
        record_audit(action="vton.retention", target_type="tryon.vtonupload", after=counts)
    return counts


def transfer(source: Subject, target: Subject) -> int:
    moved = VtonUpload.objects.filter(**_owned(source)).update(subject_type=target.type, subject_id=target.id)
    return moved + TryOnJob.objects.filter(**_owned(source)).update(subject_type=target.type, subject_id=target.id)


def history(*, subject: Subject, days: int):
    """GET /me/tryon-history: the user's results within HISTORY_DAYS."""
    since = timezone.now() - timedelta(days=days)
    return (TryOnResult.objects.filter(job__subject_type=subject.type, job__subject_id=subject.id, deleted_at=None,
                                       created_at__gte=since, expires_at__gt=timezone.now())
            .select_related("job__product", "variant").order_by("-created_at"))  # fmt: skip


def queue_stats(*, days: int) -> dict:
    """Console GPU queue dashboard (P8-T11): metadata only, never a picture."""
    since = timezone.now() - timedelta(days=days)
    jobs = TryOnJob.objects.filter(queued_at__gte=since)
    done = jobs.filter(status__in=[J.SUCCEEDED, J.EXPIRED])
    return {
        "by_status": dict(jobs.values_list("status").annotate(n=Count("id")).values_list("status", "n")),
        "waiting": TryOnJob.objects.filter(status__in=[J.QUEUED, J.RUNNING]).count(),
        "failures": list(jobs.filter(status=J.FAILED).values("error_code").annotate(n=Count("id")).order_by("-n")),
        "avg_gpu_seconds": done.aggregate(v=Avg("gpu_seconds"))["v"],
        "cost_per_result": done.aggregate(v=Avg("cost_estimate_amount"))["v"],
        "models": list(done.exclude(model_version="").values("model_version").annotate(n=Count("id"))
                       .order_by("-n")),  # fmt: skip
        "spent_today": _spent_today(),
        "flagged": list(TryOnResult.objects.filter(created_at__gte=since).exclude(safety_flags={})
                        .values("public_id", "safety_flags", "quality_score", "created_at")[:50]),  # fmt: skip
        "rejected": dict(VtonUpload.objects.filter(created_at__gte=since, status=U.REJECTED)
                         .values_list("reject_reason").annotate(n=Count("id")).values_list("reject_reason", "n")),
    }  # fmt: skip
