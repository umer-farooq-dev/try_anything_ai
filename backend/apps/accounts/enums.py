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


class LoginProvider(models.TextChoices):
    """Third-party sign-in providers the console can configure (ADR-004: Google only)."""

    GOOGLE = "google"
