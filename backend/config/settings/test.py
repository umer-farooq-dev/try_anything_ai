import os
from pathlib import Path

import environ

# Tests run on PostgreSQL (ADR-006): DATABASE_URL from the environment/.env, else the local default.
environ.Env.read_env(Path(__file__).resolve().parents[3] / ".env")
os.environ.setdefault("SECRET_KEY", "test-only-secret")
os.environ.setdefault("DATABASE_URL", "postgres://tryanything:tryanything@localhost:5432/tryanything")
os.environ.setdefault("STORAGE_ACCESS_KEY", "test")
os.environ.setdefault("STORAGE_SECRET_KEY", "test")
os.environ.setdefault("STORAGE_BUCKET_PREFIX", "test")

from .base import *  # noqa: E402, F403

DEBUG = False
ALLOWED_HOSTS = ["testserver"]
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.InMemoryStorage"},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}

# Media lives in object storage; a prefix keeps the live server (E2E) from treating every URL as a media file.
MEDIA_URL = "/media/"

# No collected static dir in tests; serve from finders instead of warning.
WHITENOISE_AUTOREFRESH = True

LOCALIZATION_FAKE_TRANSLATOR = True
INFERENCE_FAKE_PROVIDER = True
CELERY_TASK_ALWAYS_EAGER = True
CELERY_TASK_EAGER_PROPAGATES = True

# moto fakes AWS in tests; never point tests at a real endpoint from .env.
STORAGE_ENDPOINT_URL = None
STORAGE_PUBLIC_ENDPOINT_URL = None
