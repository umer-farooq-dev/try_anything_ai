import os
from pathlib import Path

# Local development only: insecure key and SQLite unless DATABASE_URL points at the compose PostgreSQL.
os.environ.setdefault("SECRET_KEY", "local-development-only-not-a-secret")
os.environ.setdefault("DATABASE_URL", f"sqlite:///{(Path(__file__).resolve().parents[2] / 'db.sqlite3').as_posix()}")

from .base import *  # noqa: E402, F403

DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]"]
