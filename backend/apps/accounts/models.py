from django.contrib.auth.models import AbstractUser

from apps.core.models import PublicIdMixin


class User(PublicIdMixin, AbstractUser):
    """Custom user from day one (Django requires it before the first migration).

    The docs/04 §2 fields (CITEXT email login, status, locale, display currency, country …) arrive in P2-T01.
    """

    PUBLIC_ID_PREFIX = "usr"
