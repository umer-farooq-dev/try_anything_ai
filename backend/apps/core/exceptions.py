"""Domain exceptions and the error-code registry (docs/05 §1.3, ADR-029). Only these codes exist."""

ERROR_CODES: dict[str, int] = {
    "VALIDATION_ERROR": 400,
    "INVALID_STATE_TRANSITION": 400,
    "UPLOAD_INVALID": 400,
    "NOT_AUTHENTICATED": 401,
    "SUBJECT_REQUIRED": 401,
    "MFA_REQUIRED": 401,
    "REAUTH_REQUIRED": 401,
    "PAYMENT_REQUIRED": 402,
    "PERMISSION_DENIED": 403,
    "EMAIL_NOT_VERIFIED": 403,
    "ENTITLEMENT_DENIED": 403,
    "CONSENT_REQUIRED": 403,
    "GUEST_LIMIT_SIGNUP_REQUIRED": 403,
    "NOT_FOUND": 404,
    "METHOD_NOT_ALLOWED": 405,
    "NOT_ACCEPTABLE": 406,
    "CONFLICT": 409,
    "IDEMPOTENCY_KEY_REUSED": 409,
    "ALREADY_EXISTS": 409,
    "EXPIRED": 410,
    "UNSUPPORTED_MEDIA_TYPE": 415,
    "UNSUPPORTED_PRODUCT": 422,
    "UNSUPPORTED_GARMENT": 422,
    "RATE_LIMITED": 429,
    "QUOTA_EXCEEDED": 429,
    "INTERNAL_ERROR": 500,
    "SERVICE_UNAVAILABLE": 503,
    "FEATURE_DISABLED": 503,
}

RETRYABLE_CODES = {"RATE_LIMITED", "SERVICE_UNAVAILABLE", "INTERNAL_ERROR"}


class DomainError(Exception):
    """Base for errors raised by services; the API handler turns them into the error envelope."""

    code = "VALIDATION_ERROR"

    def __init__(self, code: str | None = None, *, fields: dict | None = None, details: dict | None = None):
        self.code = code or self.code
        if self.code not in ERROR_CODES:
            raise ValueError(f"Unknown error code {self.code!r}; add it via ADR first.")
        self.fields = fields or {}
        self.details = details or {}
        super().__init__(self.code)

    @property
    def status(self) -> int:
        return ERROR_CODES[self.code]


class InvalidStateTransition(DomainError):
    code = "INVALID_STATE_TRANSITION"


class IdempotencyKeyReused(DomainError):
    code = "IDEMPOTENCY_KEY_REUSED"


class RetryableError(Exception):
    """Transient failure inside a Celery task; the task retries with backoff (ADR-007)."""


class ImmutableRecordError(Exception):
    """Programming error: an immutable record was updated or deleted."""
