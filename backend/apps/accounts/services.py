from django.core.exceptions import ValidationError
from django.db import transaction

from apps.core import crypto
from apps.core.services import record_audit

from .models import LoginProviderConfig


@transaction.atomic
def save_login_provider(provider: str, *, enabled: bool, client_id: str, secret: str, actor, request=None):
    """Console save (ADR-031). A blank `secret` keeps the stored one; a provider can only go live fully configured."""
    config, _ = LoginProviderConfig.objects.select_for_update().get_or_create(provider=provider)
    client_id = client_id.strip()
    secret = secret.strip()
    if enabled and not (client_id and (secret or config.has_secret)):
        raise ValidationError({"enabled": "missing_credentials"})
    before = {"enabled": config.enabled, "client_id": config.client_id, "credentials_saved": config.has_secret}
    config.enabled = enabled
    config.client_id = client_id
    if secret:
        config.secret_encrypted = crypto.encrypt(secret)
    config.updated_by = actor
    config.save()
    after = {"enabled": config.enabled, "client_id": config.client_id, "credentials_saved": config.has_secret}
    after["credentials_changed"] = bool(secret)
    record_audit(
        action="login_provider.updated",
        target_type="accounts.loginproviderconfig",
        target_public_id=provider,
        actor=actor,
        before=before,
        after=after,
        request=request,
    )
    return config
