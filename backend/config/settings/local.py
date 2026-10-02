import os
from pathlib import Path

import environ

# .env wins over the fallbacks below.
environ.Env.read_env(Path(__file__).resolve().parents[3] / ".env")

# Local development only: insecure key; PostgreSQL is required (ArrayField, citext, FTS — ADR-006).
os.environ.setdefault("SECRET_KEY", "local-development-only-not-a-secret")
os.environ.setdefault("DATABASE_URL", "postgres://tryanything:tryanything@localhost:5432/tryanything")
# Local S3 (moto server, ADR-030) from infra/docker/compose.yml.
os.environ.setdefault("STORAGE_ENDPOINT_URL", "http://localhost:9000")
os.environ.setdefault("STORAGE_ACCESS_KEY", "minio-local")
os.environ.setdefault("STORAGE_SECRET_KEY", "minio-local-secret")

from .base import *  # noqa: E402, F403

DEBUG = True
LOCALIZATION_FAKE_TRANSLATOR = True
INFERENCE_FAKE_PROVIDER = env.bool("INFERENCE_FAKE_PROVIDER", default=True)  # noqa: F405
# Machines without Redis/worker (no Docker): run Celery tasks inline in the request.
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=False)  # noqa: F405
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
