from django.db import models


class UserStatus(models.TextChoices):
    ACTIVE = "ACTIVE"
    SUSPENDED = "SUSPENDED"
    DELETION_PENDING = "DELETION_PENDING"
    DELETED = "DELETED"


class DeviceClass(models.TextChoices):
    MOBILE = "MOBILE"
    TABLET = "TABLET"
    DESKTOP = "DESKTOP"
    UNKNOWN = "UNKNOWN"


class ConsentPurpose(models.TextChoices):
    TERMS = "TERMS"
    PRIVACY = "PRIVACY"
    CAMERA_LIVE = "CAMERA_LIVE"
    PHOTO_UPLOAD = "PHOTO_UPLOAD"
    PHOTO_REUSE = "PHOTO_REUSE"
    PERSONALIZATION = "PERSONALIZATION"
    ANALYTICS = "ANALYTICS"
    MARKETING = "MARKETING"


class ConsentSource(models.TextChoices):
    WEB = "WEB"
    ADMIN = "ADMIN"
    API = "API"


class LoginProvider(models.TextChoices):
    """Third-party sign-in providers the console can configure (ADR-004: Google only)."""

    GOOGLE = "google"
