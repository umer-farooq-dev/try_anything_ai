"""Select settings from the ENVIRONMENT variable."""

import os

_environment = os.getenv("ENVIRONMENT", "local").lower()

if _environment == "test":
    from .test import *  # noqa: F403
elif _environment in {"production", "server"}:
    from .production import *  # noqa: F403
else:
    from .local import *  # noqa: F403

