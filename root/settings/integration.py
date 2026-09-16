"""Compose CI tests: real PostgreSQL database; isolated test cache and file storage."""
from django.core.exceptions import ImproperlyConfigured

from .test import *  # noqa: F403

DATABASES = {"default": env.db("DATABASE_URL")}  # noqa: F405
if DATABASES["default"]["ENGINE"] != "django.db.backends.postgresql":
    raise ImproperlyConfigured("Integration tests require PostgreSQL.")
