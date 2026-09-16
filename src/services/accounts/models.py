from django.contrib.auth.models import AbstractUser
from django.core.exceptions import ValidationError
from django.db import models
from django_resized import ResizedImageField

from src.core.bll import get_action_urls
from src.core.models import phone_number_null_or_validator


class UserType(models.TextChoices):
    administration = 'administration', 'Administration'
    client = 'client', 'Client'


class ImmutableConsentQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ValidationError("Consent history cannot be updated.")

    def delete(self):
        raise ValidationError("Consent history cannot be deleted directly.")


class User(AbstractUser):
    email = models.EmailField(unique=True, max_length=200)
    profile_image = ResizedImageField(
        upload_to='accounts/images/profiles/', null=True, blank=True, size=[250, 250], quality=75, force_format='PNG',
        help_text='size of logo must be 250*250 and format must be png image file', crop=['middle', 'center']
    )
    phone_number = models.CharField(
        max_length=14, blank=True, default='',
        validators=[phone_number_null_or_validator]
    )
    user_type = models.CharField(max_length=50, choices=UserType.choices, default=UserType.client)
    description = models.TextField(blank=True, default='')
    preferred_language = models.ForeignKey(
        "configuration.Language", on_delete=models.SET_NULL, null=True, blank=True, related_name="preferred_by_users",
    )
    timezone = models.CharField(max_length=64, default="UTC")

    REQUIRED_FIELDS = ["username"]
    USERNAME_FIELD = "email"

    allowed_actions = ['delete', 'detail', 'list']

    class Meta:
        ordering = ['-id']
        verbose_name = 'User'
        verbose_name_plural = 'Users'

    def __str__(self):
        return self.get_full_name() or self.username or self.email

    def delete(self, *args, **kwargs):
        if self.profile_image:
            self.profile_image.delete(save=False)
        super().delete(*args, **kwargs)

    def get_display_fields(self):
        return ['id', 'first_name', 'last_name', 'email', 'user_type', 'is_active', 'is_staff']

    def get_action_urls(self, user):
        return get_action_urls(self, user, True)

    def save(self, *args, **kwargs):
        if (self.is_staff or self.is_superuser) and self.user_type == UserType.client:
            self.user_type = UserType.administration

        super().save(*args, **kwargs)


class ConsentRecord(models.Model):
    class Kind(models.TextChoices):
        TERMS = "terms", "Terms of service"
        PRIVACY = "privacy", "Privacy policy"
        MARKETING = "marketing", "Marketing communication"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="consent_records")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    granted = models.BooleanField()
    policy_version = models.CharField(max_length=30)
    recorded_at = models.DateTimeField(auto_now_add=True)

    objects = ImmutableConsentQuerySet.as_manager()

    class Meta:
        ordering = ["-recorded_at", "-pk"]
        constraints = [models.UniqueConstraint(
            fields=["user", "kind", "policy_version"], name="consent_user_kind_policy_unique",
        )]

    def __str__(self):
        return f"{self.user_id}: {self.kind} ({self.policy_version})"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ValidationError("Consent history cannot be updated.")
        kwargs["force_insert"] = True
        return super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ValidationError("Consent history cannot be deleted directly.")


class AccountDeletionRequest(models.Model):
    class Status(models.TextChoices):
        SCHEDULED = "scheduled", "Scheduled"
        CANCELLED = "cancelled", "Cancelled"
        COMPLETED = "completed", "Completed"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="deletion_requests")
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SCHEDULED)
    requested_at = models.DateTimeField(auto_now_add=True)
    scheduled_for = models.DateTimeField()
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at", "-pk"]
        constraints = [models.UniqueConstraint(
            fields=["user"], condition=models.Q(status="scheduled"), name="one_scheduled_deletion_per_user",
        )]

    def __str__(self):
        return f"{self.user_id}: {self.status}"
