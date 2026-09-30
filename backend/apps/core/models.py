import re

from django.db import models
from ulid import ULID

from .enums import ActorType, SubjectType
from .exceptions import ImmutableRecordError

PUBLIC_ID_RE = re.compile(r"^[a-z]{3}_[0-9A-HJKMNP-TV-Z]{26}$")


def new_public_id(prefix: str) -> str:
    return f"{prefix}_{ULID()}"


class BaseModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class PublicIdMixin(models.Model):
    """Exposed models get `<prefix>_<ULID>` (ADR-009). Subclasses set PUBLIC_ID_PREFIX."""

    PUBLIC_ID_PREFIX = ""
    public_id = models.CharField(max_length=40, unique=True, editable=False)

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self.public_id:
            self.public_id = new_public_id(self.PUBLIC_ID_PREFIX)
        super().save(*args, **kwargs)


class AppendOnlyQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableRecordError(f"{self.model.__name__} rows are immutable.")

    def delete(self):
        raise ImmutableRecordError(f"{self.model.__name__} rows cannot be deleted.")


class ImmutableModel(models.Model):
    """Append-only record: inserts only (docs/04 §0 'Immutable')."""

    objects = AppendOnlyQuerySet.as_manager()

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableRecordError(f"{type(self).__name__} rows are immutable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableRecordError(f"{type(self).__name__} rows cannot be deleted.")


class AuditEvent(BaseModel, ImmutableModel):
    actor_type = models.CharField(max_length=10, choices=ActorType.choices)
    actor_id = models.BigIntegerField(null=True, blank=True)
    action = models.CharField(max_length=80)
    target_type = models.CharField(max_length=60)
    target_public_id = models.CharField(max_length=40, blank=True)
    before = models.JSONField(null=True, blank=True)
    after = models.JSONField(null=True, blank=True)
    ip_prefix = models.CharField(max_length=45, null=True, blank=True)  # noqa: DJ001 - docs/04 §1 allows null
    trace_id = models.CharField(max_length=64, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=["target_type", "target_public_id", "created_at"]),
            models.Index(fields=["action", "created_at"]),
        ]

    def __str__(self):
        return f"{self.action} {self.target_type}:{self.target_public_id}"


class IdempotencyRecord(BaseModel):
    scope = models.CharField(max_length=60)
    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    key = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    response_status = models.SmallIntegerField()
    response_body = models.JSONField()
    expires_at = models.DateTimeField(db_index=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["scope", "subject_type", "subject_id", "key"], name="idempotency_scope_subject_key"
            ),
        ]
        indexes = [models.Index(fields=["subject_type", "subject_id"])]

    def __str__(self):
        return f"{self.scope}:{self.key}"
