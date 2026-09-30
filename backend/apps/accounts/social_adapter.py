"""Social sign-in apps come from the console-managed LoginProviderConfig rows (ADR-031), never from settings/env."""

from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from allauth.socialaccount.models import SocialApp

from apps.core import crypto

from . import selectors


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    def list_apps(self, request, provider=None, client_id=None):
        apps = []
        for config in selectors.enabled_login_providers():
            if (provider and config.provider != provider) or (client_id and config.client_id != client_id):
                continue
            # Unsaved SocialApp, as allauth builds for settings-configured apps; disabled providers simply vanish.
            apps.append(
                SocialApp(
                    provider=config.provider,
                    name=config.get_provider_display(),
                    client_id=config.client_id,
                    secret=crypto.decrypt(config.secret_encrypted),
                )
            )
        return apps
