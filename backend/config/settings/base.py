"""Settings shared by every environment. Values come from the environment (docs/11 §4); secrets never default."""

from pathlib import Path

import environ
import sentry_sdk
from kombu import Queue

from apps.core.logging import configure as configure_logging

BASE_DIR = Path(__file__).resolve().parents[2]  # backend/
REPO_DIR = BASE_DIR.parent

env = environ.Env()
environ.Env.read_env(REPO_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
ENVIRONMENT = env("ENVIRONMENT", default="local")  # shown as the control console banner
DEBUG = env.bool("DEBUG", default=False)
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
AUTH_USER_MODEL = "accounts.User"
# Customers sign in on the website (allauth); staff use /control/login/, which has its own redirects.
LOGIN_URL = "account_login"
LOGIN_REDIRECT_URL = "website:home"  # the customer account area (/account/) replaces this in P2-T11

INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "drf_spectacular",
    "django_celery_beat",
    "django_prometheus",
    "waffle",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    "allauth.mfa",
    "apps.core",
    "apps.accounts",
    "apps.localization",
    "apps.content",
    "apps.catalog",
    "apps.ingestion",
    "apps.affiliate",
    "apps.analytics",
    "apps.subscriptions",
    "apps.billing",
    "apps.assets",
    "apps.tryon",
    "apps.engagement",
    "apps.partners",
    "apps.website",
    "apps.control",
]

MIDDLEWARE = [
    "django_prometheus.middleware.PrometheusBeforeMiddleware",
    "apps.core.middleware.RequestIDMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "allauth.account.middleware.AccountMiddleware",
    "apps.accounts.middleware.SessionMetaMiddleware",
    "apps.accounts.middleware.GuestMiddleware",
    "apps.localization.middleware.LocalizationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "waffle.middleware.WaffleMiddleware",
    "django_prometheus.middleware.PrometheusAfterMiddleware",
]

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.website.context_processors.auth_theme",
            ],
        },
    },
]

DATABASES = {"default": env.db("DATABASE_URL")}
DATABASES["default"].setdefault("CONN_MAX_AGE", 60)

CACHES = {"default": env.cache("REDIS_URL", default="locmemcache://")}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# Authentication (ADR-004): allauth, email login, Argon2. Older hashes are upgraded on the next login.
AUTHENTICATION_BACKENDS = [
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
# Email uniqueness is the case-insensitive Lower(email) constraint, which auth.W004 cannot see.
SILENCED_SYSTEM_CHECKS = ["auth.W004"]
ACCOUNT_LOGIN_METHODS = {"email"}
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*", "password2*"]
ACCOUNT_USER_MODEL_USERNAME_FIELD = None
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_EMAIL_VERIFICATION = "optional"  # verification is enforced before paid checkout (ADR-004), not at login
ACCOUNT_ADAPTER = "apps.accounts.adapter.AccountAdapter"
ACCOUNT_EMAIL_NOTIFICATIONS = True  # security notices (password/email changed, MFA) — text from content.EmailTemplate
ACCOUNT_PREVENT_ENUMERATION = True  # identical responses for known/unknown emails (P2-T02)
ACCOUNT_EMAIL_UNKNOWN_ACCOUNTS = True  # unknown emails get a mail too, so both paths do the same work
# docs/05 §1.9: 5/min per IP prefix + 10/hour per email (allauth hashes the key). Other actions keep allauth defaults.
ACCOUNT_RATE_LIMITS = {"login_failed": "5/m/ip,10/h/key"}
# Third-party sign-in: credentials and on/off live in the console (ADR-031). Only protocol constants are here.
SOCIALACCOUNT_ADAPTER = "apps.accounts.social_adapter.SocialAccountAdapter"
SOCIALACCOUNT_PROVIDERS = {"google": {"SCOPE": ["openid", "email", "profile"]}}
SOCIALACCOUNT_EMAIL_AUTHENTICATION = False  # no silent merge with a password account (ADR-004)
SOCIALACCOUNT_EMAIL_AUTHENTICATION_AUTO_CONNECT = False
SESSION_COOKIE_NAME = "ta_session"  # docs/05 §1.2
SESSION_COOKIE_AGE = 14 * 24 * 60 * 60  # users 14 d (docs/09 §4)
STAFF_SESSION_AGE = 12 * 60 * 60  # staff 12 h, set at sign-in by AccountAdapter.post_login
# Staff MFA (ADR-004/023): TOTP + recovery codes, mandatory before any /control/ page; re-auth window 10 min.
MFA_SUPPORTED_TYPES = ["totp", "recovery_codes"]
# Testing servers only: CONTROL_REQUIRE_MFA=false lets staff into /control/ with a password alone. Keep on for launch.
CONTROL_REQUIRE_MFA = env.bool("CONTROL_REQUIRE_MFA", default=True)
ACCOUNT_REAUTHENTICATION_TIMEOUT = 10 * 60

# Languages, currencies and countries are data (ADR-025); these are Django's engine defaults only.
LANGUAGE_CODE = "en"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "var" / "static"
STATICFILES_DIRS = [BASE_DIR / "static"]
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Object storage (ADR-008). Buckets are `<prefix>-<purpose>`; see apps/core/storage.py.
STORAGE_ENDPOINT_URL = env("STORAGE_ENDPOINT_URL", default=None)
STORAGE_PUBLIC_ENDPOINT_URL = env("STORAGE_PUBLIC_ENDPOINT_URL", default=STORAGE_ENDPOINT_URL)
STORAGE_ACCESS_KEY = env("STORAGE_ACCESS_KEY")
STORAGE_SECRET_KEY = env("STORAGE_SECRET_KEY")
STORAGE_REGION = env("STORAGE_REGION", default="us-east-1")
STORAGE_BUCKET_PREFIX = env("STORAGE_BUCKET_PREFIX", default="local")
CDN_BASE_URL = env("CDN_BASE_URL", default="http://localhost:9000")

# MediaPipe pose model for the image classifier (P3-T09); fetched and hash-checked on first use if missing.
# Site origins allowed to PUT photos straight into the private-uploads bucket (photo try-on); infra, per environment.
STORAGE_CORS_ORIGINS = env.list("STORAGE_CORS_ORIGINS", default=["http://localhost:8017"])
CLAMAV_HOST = env("CLAMAV_HOST", default="")  # clamd container (docs/09 §2); empty = skip only when DEBUG
CLAMAV_PORT = env.int("CLAMAV_PORT", default=3310)
POSE_MODEL_PATH = env("POSE_MODEL_PATH", default=str(BASE_DIR / "var" / "models" / "pose_landmarker_lite.task"))

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="TryAnything AI <noreply@localhost>")
EMAIL_CONFIG = env.email("EMAIL_URL", default="consolemail://")
vars().update(EMAIL_CONFIG)

DATA_UPLOAD_MAX_MEMORY_SIZE = 1024 * 1024  # docs/09 §4
CDN_ORIGIN = env("CDN_ORIGIN", default="")  # e.g. https://cdn.example.com; added to the CSP (docs/09 §4)
MESSAGE_TAGS = {40: "danger"}  # messages.ERROR → Bootstrap's alert-danger (console + website)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "EXCEPTION_HANDLER": "apps.core.api.exceptions.handler",
    "DEFAULT_PAGINATION_CLASS": "apps.core.api.pagination.CursorPagination",
    # docs/05 §1.9; counted in the cache (Redis in deployments).
    "DEFAULT_THROTTLE_RATES": {
        "guest_session_create": "10/hour",
        "anon_catalog": "120/min",
        "events": "120/min",
        "tryon": "60/min",
    },
}

# OpenAPI contract (docs/05, ADR-010). docs/openapi.yaml is committed; tests fail when code drifts from it.
SPECTACULAR_SETTINGS = {
    "TITLE": "TryAnything AI API",
    "DESCRIPTION": "Contract for the website and the future Flutter app. Every non-2xx response uses ErrorEnvelope.",
    "VERSION": "1",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": "/api/v1",
    "ENUM_NAME_OVERRIDES": {"TryOnDeviceClassEnum": "apps.tryon.enums.DeviceClass"},
    "APPEND_COMPONENTS": {
        "schemas": {
            "ErrorEnvelope": {
                "type": "object",
                "required": ["error"],
                "properties": {
                    "error": {
                        "type": "object",
                        "required": ["code", "message", "fields", "retryable", "trace_id", "details"],
                        "properties": {
                            "code": {"type": "string", "description": "One of the docs/05 §1.3 registry codes"},
                            "message": {"type": "string"},
                            "fields": {"type": "object", "additionalProperties": {"type": "array", "items": {}}},
                            "retryable": {"type": "boolean"},
                            "trace_id": {"type": "string"},
                            "details": {"type": "object"},
                        },
                    }
                },
            }
        }
    },
}

# Celery (ADR-007, docs/11 §2). Payloads carry public IDs only; every task is idempotent.
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
CELERY_RESULT_BACKEND = env("CELERY_RESULT_BACKEND", default=CELERY_BROKER_URL)
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = TIME_ZONE
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_REJECT_ON_WORKER_LOST = True
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
CELERY_TASK_TIME_LIMIT = 15 * 60
CELERY_TASK_DEFAULT_QUEUE = "default"
# Priorities within a queue (photo try-on: PRIORITY_QUEUE plans first). Redis: 0 = served first.
CELERY_BROKER_TRANSPORT_OPTIONS = {"priority_steps": [0, 3, 6, 9], "queue_order_strategy": "priority"}
CELERY_TASK_QUEUES = tuple(
    Queue(name)
    for name in (
        "default",
        "notifications",
        "billing",
        "analytics",
        "ingestion",
        "assets",
        "gpu-vton",
        "gpu-3d",
    )
)
# Routing by task-name prefix (`<app>.<verb>_<noun>`); GPU tasks are routed explicitly when they exist.
CELERY_TASK_ROUTES = {
    "ingestion.*": {"queue": "ingestion"},
    "assets.*": {"queue": "assets"},
    "billing.*": {"queue": "billing"},
    "analytics.*": {"queue": "analytics"},
    "tryon.run_vton_job": {"queue": "gpu-vton"},
    "content.send_email": {"queue": "notifications"},
}
# The asset factory always calls our own GPU server (System settings → GPU server). The fake provider exists only for
# the automated test suite (test settings), which has no GPU; local and production never fake inference.
INFERENCE_FAKE_PROVIDER = False
CELERY_BEAT_SCHEDULER = "django_celery_beat.schedulers:DatabaseScheduler"

# The "Fake" machine translator (no network) is offered in the console only where this is on (OQ-11).
LOCALIZATION_FAKE_TRANSLATOR = False

# Observability (ADR-020, docs/11 §6)
LOGGING = configure_logging(env("LOG_LEVEL", default="INFO"))
if SENTRY_DSN := env("SENTRY_DSN", default=""):
    sentry_sdk.init(dsn=SENTRY_DSN, send_default_pii=False, traces_sample_rate=0.0)
MIN_WEB_VERSION = env("MIN_WEB_VERSION", default="1.0.0")
ERROR_MESSAGE_RESOLVER = "apps.localization.selectors.error_message"

# Localization (ADR-025): Django's full language list feeds the i18n engine; the DB decides what is live.
from django.conf.global_settings import LANGUAGES as DJANGO_LANGUAGES  # noqa: E402

LANGUAGES = DJANGO_LANGUAGES
GEO_COUNTRY_HEADER = env("GEO_COUNTRY_HEADER", default="")
GEO_COUNTRY_HEADER_META = "HTTP_" + GEO_COUNTRY_HEADER.upper().replace("-", "_") if GEO_COUNTRY_HEADER else ""

# Feature flags (django-waffle, docs/13 §8): unknown names are off.
WAFFLE_SWITCH_DEFAULT = False
WAFFLE_FLAG_DEFAULT = False
WAFFLE_CREATE_MISSING_SWITCHES = False
WAFFLE_CREATE_MISSING_FLAGS = False
