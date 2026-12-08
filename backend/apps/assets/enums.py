from django.db import models


class AssetStatus(models.TextChoices):
    MISSING = "MISSING"
    GENERATING = "GENERATING"
    IN_REVIEW = "IN_REVIEW"
    LIVE = "LIVE"
    FAILED = "FAILED"


class Origin(models.TextChoices):
    AI_GENERATED = "AI_GENERATED"
    ARTIST = "ARTIST"
    PARTNER_CAD = "PARTNER_CAD"
    MANUAL_UPLOAD = "MANUAL_UPLOAD"


class AssetFormat(models.TextChoices):
    GLB = "GLB"  # a 3D model (live 3D or the 360° viewer)
    SPRITE = "SPRITE"  # the product photo cut out (live 2D try-on, P9: no GPU)


class VersionState(models.TextChoices):
    DRAFT = "DRAFT"
    AUTO_VALIDATED = "AUTO_VALIDATED"
    HUMAN_APPROVED = "HUMAN_APPROVED"
    PUBLISHED = "PUBLISHED"
    REJECTED = "REJECTED"
    RETIRED = "RETIRED"


class JobStatus(models.TextChoices):
    QUEUED = "QUEUED"
    BG_REMOVAL = "BG_REMOVAL"
    GENERATING = "GENERATING"
    SCALING = "SCALING"
    VALIDATING = "VALIDATING"
    DONE = "DONE"
    FAILED = "FAILED"


class JobError(models.TextChoices):
    NO_CLEAN_IMAGE = "NO_CLEAN_IMAGE"
    NO_DIMENSIONS = "NO_DIMENSIONS"
    BG_REMOVAL_FAILED = "BG_REMOVAL_FAILED"
    GENERATION_FAILED = "GENERATION_FAILED"
    TIMEOUT = "TIMEOUT"
    VALIDATION_FAILED = "VALIDATION_FAILED"
    LICENCE_BLOCKED = "LICENCE_BLOCKED"


class ReviewDecision(models.TextChoices):
    APPROVE = "APPROVE"
    REJECT = "REJECT"
    SEND_TO_ARTIST = "SEND_TO_ARTIST"


class ModelPurpose(models.TextChoices):
    BG_REMOVAL = "BG_REMOVAL"
    IMAGE_TO_3D = "IMAGE_TO_3D"
    VTON = "VTON"


class Anchor(models.TextChoices):
    NOSE_BRIDGE = "NOSE_BRIDGE"
    WRIST_CENTER = "WRIST_CENTER"
    EARLOBE_LEFT = "EARLOBE_LEFT"
    EARLOBE_RIGHT = "EARLOBE_RIGHT"
    NECK_BASE = "NECK_BASE"
    FINGER = "FINGER"
    BODY_CENTER = "BODY_CENTER"  # clothing mesh origin: torso centre, pose tracker
    NONE = "NONE"  # 360° viewer only


class Occluder(models.TextChoices):
    HEAD_V1 = "HEAD_V1"
    HAND_V1 = "HAND_V1"
    NONE = "NONE"


class ScaleAxis(models.TextChoices):
    X = "X"  # width (glasses frame, watch case, bag)
    Y = "Y"  # height (earring drop)
    Z = "Z"  # depth (shoe length)


# The checklist a reviewer ticks (docs/04 §5 QAReview).
CHECKLIST = ("scale_ok", "shape_ok", "logo_ok", "color_ok", "anchors_ok", "device_render_ok")
