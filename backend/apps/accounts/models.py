from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.db.models.functions import Lower

from apps.core.enums import SubjectType
from apps.core.models import BaseModel, ImmutableModel, PublicIdMixin

from .enums import ConsentPurpose, ConsentSource, DeviceClass, LoginProvider, UserStatus


class UserManager(BaseUserManager["User"]):
    use_in_migrations = True

    def get_by_natural_key(self, username):
        # Case-insensitive login, like the CITEXT column docs/04 §2 describes.
        return self.get(email__iexact=username)

    def create_user(self, email, password=None, **fields):
        if not email:
            raise ValueError("Email is required")
        user = self.model(email=self.normalize_email(email), **fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, password=None, **fields):
        return self.create_user(email, password, is_staff=True, is_superuser=True, **fields)


class User(PublicIdMixin, BaseModel, AbstractBaseUser, PermissionsMixin):
    """docs/04 §2. Email is the login id; social identities live in allauth's SocialAccount."""

    PUBLIC_ID_PREFIX = "usr"

    # Django 5.1 removed CITextField: case-insensitive uniqueness is the Lower(email) constraint below.
    email = models.EmailField(max_length=254)
    status = models.CharField(max_length=20, choices=UserStatus.choices, default=UserStatus.ACTIVE)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    display_name = models.CharField(max_length=80, blank=True)
    locale = models.CharField(max_length=35, blank=True)  # enabled Language.code; blank = site default
    timezone = models.CharField(max_length=50, default="UTC")
    display_currency = models.CharField(max_length=3, blank=True)  # enabled Currency.code; blank = site default
    country = models.CharField(max_length=2, blank=True)  # viewer country preference (ADR-027)
    is_staff = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [models.UniqueConstraint(Lower("email"), name="accounts_user_email_ci_unique")]
        permissions = [("manage_staff", "Can add, edit and delete staff (admin) accounts")]

    def __str__(self):
        return self.email

    def get_full_name(self):
        return self.display_name or self.email

    def get_short_name(self):
        return self.display_name or self.email


class LoginProviderConfig(BaseModel):
    """Third-party sign-in credentials, managed in the control console (ADR-031). Never shown back once saved."""

    provider = models.CharField(max_length=30, choices=LoginProvider.choices, unique=True)
    enabled = models.BooleanField(default=False)
    client_id = models.CharField(max_length=255, blank=True)
    secret_encrypted = models.TextField(blank=True)  # core.crypto token; the plain secret is never stored
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self):
        return self.provider

    @property
    def has_secret(self) -> bool:
        return bool(self.secret_encrypted)


class UserSessionMeta(BaseModel):
    """docs/04 §2: what a user sees in "your sessions". Only a hash of the Django session key is stored."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="session_metas")
    session_key_hash = models.CharField(max_length=64, unique=True)
    device_label = models.CharField(max_length=80, blank=True)  # UA family, e.g. "Chrome · Android"
    ip_prefix = models.CharField(max_length=45, blank=True)
    last_seen_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.user_id}:{self.device_label}"


class GuestSession(PublicIdMixin, BaseModel):
    """ADR-005: a guest subject. The `ta_guest` cookie carries the signed public_id; only its hash is stored."""

    PUBLIC_ID_PREFIX = "gst"

    token_hash = models.CharField(max_length=64, unique=True)
    device_class = models.CharField(max_length=10, choices=DeviceClass.choices, default=DeviceClass.UNKNOWN)
    ip_prefix = models.CharField(max_length=45, blank=True)
    ua_family = models.CharField(max_length=60, blank=True)
    risk_score = models.SmallIntegerField(default=0)  # 0-100, computed in P2-T08
    expires_at = models.DateTimeField()
    merged_into = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    merged_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["ip_prefix", "created_at"], name="accounts_guest_ip_created")]

    def __str__(self):
        return self.public_id


class ConsentPolicy(BaseModel):
    """The policy version a consent purpose is currently granted against; set in the control console (P2-T07).

    Legal purposes follow the LEGAL ContentPage versions once P2-T15 lands.
    """

    purpose = models.CharField(max_length=20, choices=ConsentPurpose.choices, unique=True)
    version = models.CharField(max_length=20)
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self):
        return f"{self.purpose}@{self.version}"


class ConsentRecord(BaseModel, ImmutableModel):
    """docs/04 §2: append-only; the latest row per (subject, purpose) is the current state."""

    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    purpose = models.CharField(max_length=20, choices=ConsentPurpose.choices)
    policy_version = models.CharField(max_length=20)
    granted = models.BooleanField()  # False = revocation
    source = models.CharField(max_length=5, choices=ConsentSource.choices)

    class Meta:
        indexes = [
            models.Index(
                fields=["subject_type", "subject_id", "purpose", "created_at"], name="accounts_consent_current"
            )
        ]

    def __str__(self):
        return f"{self.subject_type}:{self.subject_id}:{self.purpose}={self.granted}"


class CaptchaConfig(BaseModel):
    """Singleton (pk=1): Cloudflare Turnstile keys and the guest risk threshold (OQ-5, ADR-031).

    On/off is the `guest_captcha` waffle switch, flipped from the same console screen.
    """

    site_key = models.CharField(max_length=255, blank=True)
    secret_encrypted = models.TextField(blank=True)  # core.crypto token; never displayed
    risk_threshold = models.PositiveSmallIntegerField(default=70)  # 0-100; guests at or above it must pass
    updated_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self):
        return f"captcha(threshold={self.risk_threshold})"

    @property
    def has_secret(self) -> bool:
        return bool(self.secret_encrypted)
