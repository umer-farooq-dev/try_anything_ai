"""Select settings from the ENVIRONMENT variable."""

import os
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

environ.Env.read_env(Path(__file__).resolve().parents[2] / ".env")

_environment = os.getenv("ENVIRONMENT", "local").lower()

if _environment == "test":
    from .test import *  # noqa: F403
elif _environment in {"production", "server"}:
    from .production import *  # noqa: F403
elif _environment == "local":
    from .local import *  # noqa: F403
else:
    raise ImproperlyConfigured("ENVIRONMENT must be local, test or production.")
