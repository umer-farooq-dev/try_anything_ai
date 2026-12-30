from django.db import models


class SessionStatus(models.TextChoices):
    STARTED = "STARTED"
    RENDERED = "RENDERED"
    COMPLETED = "COMPLETED"
    ABANDONED = "ABANDONED"
    FAILED = "FAILED"


class FailureReason(models.TextChoices):
    PERMISSION_DENIED = "PERMISSION_DENIED"
    NO_WEBGL = "NO_WEBGL"
    MODEL_LOAD_FAILED = "MODEL_LOAD_FAILED"
    TRACKING_LOST = "TRACKING_LOST"
    UNSUPPORTED_DEVICE = "UNSUPPORTED_DEVICE"
    OTHER = "OTHER"


class DeviceClass(models.TextChoices):
    MOBILE = "MOBILE"
    TABLET = "TABLET"
    DESKTOP = "DESKTOP"


class Tier(models.TextChoices):
    LOW = "LOW"
    MID = "MID"
    HIGH = "HIGH"


class AlignmentReason(models.TextChoices):
    TOO_BIG = "TOO_BIG"
    TOO_SMALL = "TOO_SMALL"
    WRONG_PLACE = "WRONG_PLACE"
    SHAKY = "SHAKY"
    WRONG_COLOUR = "WRONG_COLOUR"
    OTHER = "OTHER"


# P7-T11 device QA checklist (docs/phases/phase-07.md MANUAL matrix); labels are translation keys.
DEVICE_CHECKS = ("yaw_60", "hidden_behind_head", "fps_24", "startup_3s", "true_scale", "colour_switch")


# --- Photo try-on (Phase 8, docs/04 §8)


class UploadStatus(models.TextChoices):
    PENDING_UPLOAD = "PENDING_UPLOAD"
    UPLOADED = "UPLOADED"
    VALIDATED = "VALIDATED"
    REJECTED = "REJECTED"
    DELETED = "DELETED"


class RejectReason(models.TextChoices):
    BAD_TYPE = "BAD_TYPE"
    TOO_LARGE = "TOO_LARGE"
    TOO_SMALL = "TOO_SMALL"
    MALWARE = "MALWARE"
    NO_PERSON = "NO_PERSON"
    MULTIPLE_PEOPLE = "MULTIPLE_PEOPLE"
    POLICY = "POLICY"


class JobStatus(models.TextChoices):
    QUEUED = "QUEUED"
    RUNNING = "RUNNING"
    POSTPROCESSING = "POSTPROCESSING"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"
    EXPIRED = "EXPIRED"


class JobError(models.TextChoices):
    INVALID_INPUT = "INVALID_INPUT"
    UNSUPPORTED_POSE = "UNSUPPORTED_POSE"
    UNSUPPORTED_GARMENT = "UNSUPPORTED_GARMENT"
    MODEL_ERROR = "MODEL_ERROR"
    TIMEOUT = "TIMEOUT"
    POLICY = "POLICY"
    PROVIDER_DOWN = "PROVIDER_DOWN"


class ResultAction(models.TextChoices):
    NONE = "NONE"
    SAVED = "SAVED"
    DELETED = "DELETED"


UPLOAD_TYPES = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}  # docs/05 §2.7


class GarmentTextureStatus(models.TextChoices):
    """ADR-038: a product's texture on the rigged garment template; only PUBLISHED ones are shown to shoppers."""

    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


class PhotoViews(models.TextChoices):
    """ADR-040: what one photo try-on makes — the front only, or the front and the back."""

    FRONT = "FRONT", "Front only"
    FRONT_BACK = "FRONT_BACK", "Front and back"


class AiProviderKind(models.TextChoices):
    """External photo try-on APIs the founder can switch on in the console (keys encrypted, ADR-031/ADR-039)."""

    OPENAI = "OPENAI", "OpenAI GPT Image"
    FLUX_VTO = "FLUX_VTO", "Black Forest Labs FLUX VTO"
    FASHN = "FASHN", "FASHN"
