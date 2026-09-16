"""Offline static collection only; never use as application runtime settings."""
from .base import *  # noqa: F403

DEBUG = False
STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "src.core.storage.ThemeStaticStorage",
}
