import hashlib
from datetime import timedelta

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.core import crypto
from apps.core.services import ip_prefix, record_audit

from .devices import device_label
from .models import LoginProviderConfig, UserSessionMeta

SESSION_TOUCH_INTERVAL = timedelta(minutes=5)  # docs/04 §2: last_seen_at updated at most every 5 min
_FRESH, _REVOKED = "fresh", "revoked"


def session_key_hash(session_key: str) -> str:
    return hashlib.sha256(session_key.encode()).hexdigest()


def _state_key(key_hash: str) -> str:
    return f"accounts:session:{key_hash}"


def touch_session(request) -> bool:
    """Record/refresh the signed-in session's meta. False = the session was revoked and must be ended."""
    key_hash = session_key_hash(request.session.session_key)
    state = cache.get(_state_key(key_hash))
    if state == _FRESH:
        return True
    if state == _REVOKED:
        return False
    meta = UserSessionMeta.objects.filter(session_key_hash=key_hash).first()
    if meta and meta.revoked_at:
        cache.set(_state_key(key_hash), _REVOKED, timeout=None)
        return False
    now = timezone.now()
    fields = {
        "user": request.user,
        "device_label": device_label(request.META.get("HTTP_USER_AGENT", ""))[:80],
        "ip_prefix": ip_prefix(request.META.get("REMOTE_ADDR")) or "",
        "last_seen_at": now,
    }
    UserSessionMeta.objects.update_or_create(session_key_hash=key_hash, defaults=fields)
    cache.set(_state_key(key_hash), _FRESH, timeout=int(SESSION_TOUCH_INTERVAL.total_seconds()))
    return True


def _revoke(metas, *, actor, request=None) -> int:
    """ADR-004: mark revoked; the session is deleted (flushed) on its next request by SessionMetaMiddleware."""
    count = 0
    for meta in metas.filter(revoked_at__isnull=True):
        meta.revoked_at = timezone.now()
        meta.save(update_fields=["revoked_at", "updated_at"])
        cache.set(_state_key(meta.session_key_hash), _REVOKED, timeout=None)
        if actor is not None:
            record_audit(
                action="session.revoked",
                target_type="accounts.user",
                target_public_id=meta.user.public_id,
                actor=actor,
                after={"device_label": meta.device_label},
                request=request,
            )
        count += 1
    return count


def revoke_session(user, session_id: int, *, actor, request=None) -> None:
    """Raises UserSessionMeta.DoesNotExist for another user's session (callers answer 404, docs/05 §1.3)."""
    meta = UserSessionMeta.objects.get(pk=session_id, user=user, revoked_at__isnull=True)
    _revoke(UserSessionMeta.objects.filter(pk=meta.pk), actor=actor, request=request)


def revoke_other_sessions(request) -> int:
    current = session_key_hash(request.session.session_key)
    others = UserSessionMeta.objects.filter(user=request.user).exclude(session_key_hash=current)
    return _revoke(others, actor=request.user, request=request)


def end_current_session(request) -> None:
    """On sign-out: the session is gone, so its meta is closed too (no audit: a normal sign-out)."""
    if request.session.session_key:
        current = session_key_hash(request.session.session_key)
        _revoke(UserSessionMeta.objects.filter(session_key_hash=current), actor=None)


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
