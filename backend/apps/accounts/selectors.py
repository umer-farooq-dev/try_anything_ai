from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from .enums import LoginProvider
from .models import LoginProviderConfig, UserSessionMeta


def active_sessions(user):
    """Sessions a user can see and revoke: not revoked, seen within the session lifetime; newest first."""
    since = timezone.now() - timedelta(seconds=settings.SESSION_COOKIE_AGE)
    return UserSessionMeta.objects.filter(user=user, revoked_at__isnull=True, last_seen_at__gte=since).order_by(
        "-last_seen_at"
    )


def login_providers() -> list[LoginProviderConfig]:
    """One config per supported provider, unsaved defaults for ones never configured (console list)."""
    saved = {config.provider: config for config in LoginProviderConfig.objects.all()}
    return [saved.get(provider, LoginProviderConfig(provider=provider)) for provider in LoginProvider.values]


def enabled_login_providers() -> list[LoginProviderConfig]:
    return list(LoginProviderConfig.objects.filter(enabled=True).exclude(client_id="").exclude(secret_encrypted=""))
