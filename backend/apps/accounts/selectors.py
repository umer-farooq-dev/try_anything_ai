from .enums import LoginProvider
from .models import LoginProviderConfig


def login_providers() -> list[LoginProviderConfig]:
    """One config per supported provider, unsaved defaults for ones never configured (console list)."""
    saved = {config.provider: config for config in LoginProviderConfig.objects.all()}
    return [saved.get(provider, LoginProviderConfig(provider=provider)) for provider in LoginProvider.values]


def enabled_login_providers() -> list[LoginProviderConfig]:
    return list(LoginProviderConfig.objects.filter(enabled=True).exclude(client_id="").exclude(secret_encrypted=""))
