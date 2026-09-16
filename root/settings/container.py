"""Local Compose runtime: collected static assets, no debug pages."""
from .local import *  # noqa: F403

DEBUG = False
MIDDLEWARE.insert(2, "whitenoise.middleware.WhiteNoiseMiddleware")  # noqa: F405
STORAGES["staticfiles"] = {  # noqa: F405
    "BACKEND": "src.core.storage.ThemeStaticStorage",
}
