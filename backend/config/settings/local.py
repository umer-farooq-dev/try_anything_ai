import os
from pathlib import Path

import environ

# .env wins over the fallbacks below.
environ.Env.read_env(Path(__file__).resolve().parents[3] / ".env")

# Local development only: insecure key and SQLite unless DATABASE_URL points at the compose PostgreSQL.
os.environ.setdefault("SECRET_KEY", "local-development-only-not-a-secret")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(Path(__file__).resolve().parents[2] / 'db.sqlite3').as_posix()}")
# Local MinIO from infra/docker/compose.yml.
os.environ.setdefault("STORAGE_ENDPOINT_URL", "http://localhost:9000")
os.environ.setdefault("STORAGE_ACCESS_KEY", "minio-local")
os.environ.setdefault("STORAGE_SECRET_KEY", "minio-local-secret")

from .base import *  # noqa: E402, F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
