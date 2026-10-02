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
