import hashlib
from dataclasses import dataclass
from datetime import timedelta
from importlib import import_module

import waffle
from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core import signing
from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from waffle.models import Switch

from apps.core import crypto
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.models import new_public_id
from apps.core.services import ip_prefix, record_audit
from apps.core.subjects import Subject, transfer_subject

from . import captcha
from .devices import device_class, device_label
from .enums import ConsentPurpose, DeviceClass, UserStatus
from .models import (
    CaptchaConfig,
    ConsentPolicy,
    ConsentRecord,
    GuestSession,
    LoginProviderConfig,
    User,
    UserSessionMeta,
)

GUEST_COOKIE = "ta_guest"
GUEST_TTL = timedelta(days=30)  # ADR-005 / docs/04: sliding on use...
GUEST_MAX_AGE = timedelta(days=90)  # ...never beyond 90 days from creation
_GUEST_SALT = "accounts.guest"


def _token_hash(cookie_value: str) -> str:
    return hashlib.sha256(cookie_value.encode()).hexdigest()


def guest_from_cookie(cookie_value: str | None) -> GuestSession | None:
    """A live guest for a validly signed `ta_guest` value; tampered, expired or merged → None."""
    if not cookie_value:
        return None
    try:
        signing.Signer(salt=_GUEST_SALT).unsign(cookie_value)
    except signing.BadSignature:
        return None
    return GuestSession.objects.filter(
        token_hash=_token_hash(cookie_value), expires_at__gt=timezone.now(), merged_into__isnull=True
    ).first()


def guest_cookie_value(guest: GuestSession) -> str:
    """The signed `ta_guest` value (deterministic, so it is never stored — only its hash)."""
    return signing.Signer(salt=_GUEST_SALT).sign(guest.public_id)


_AUTOMATION_UA = ("bot", "crawl", "spider", "curl", "wget", "python", "headless", "httpclient", "java/")


def guest_risk_score(request) -> int:
    """0-100 from IP prefix + UA family only (ADR-005: no invasive fingerprinting).

    ponytail: fixed heuristic weights; the admin-set threshold decides when it matters. Tune from real abuse data.
    """
    user_agent = request.META.get("HTTP_USER_AGENT", "")
    score = 0
    if not user_agent:
        score += 40
    elif any(token in user_agent.lower() for token in _AUTOMATION_UA):
        score += 60
    elif device_class(user_agent) == DeviceClass.UNKNOWN:
        score += 20
    prefix = ip_prefix(request.META.get("REMOTE_ADDR"))
    if prefix:
        recent = GuestSession.objects.filter(ip_prefix=prefix, created_at__gte=timezone.now() - timedelta(hours=1))
        score += min(recent.count() * 10, 50)  # many new guests from one network in the last hour
    return min(score, 100)


def _require_captcha(request, risk: int, token: str) -> None:
    """Behind the `guest_captcha` switch: guests at/above the console threshold must pass Turnstile (OQ-5)."""
    if not waffle.switch_is_active("guest_captcha"):
        return
    config = CaptchaConfig.objects.filter(pk=1).first()
    if config is None or not (config.site_key and config.has_secret) or risk < config.risk_threshold:
        return
    details = {"captcha": {"provider": "turnstile", "site_key": config.site_key}}
    if not token:
        raise DomainError("VALIDATION_ERROR", fields={"captcha_token": ["required"]}, details=details)
    try:
        passed = captcha.verify(
            secret=crypto.decrypt(config.secret_encrypted), token=token, remote_ip=request.META.get("REMOTE_ADDR")
        )
    except captcha.CaptchaUnavailable as exc:
        raise DomainError("SERVICE_UNAVAILABLE") from exc  # fail closed, only for risky guests
    if not passed:
        raise DomainError("VALIDATION_ERROR", fields={"captcha_token": ["invalid"]}, details=details)


def create_guest_session(*, request, captcha_token: str = "") -> GuestSession:
    user_agent = request.META.get("HTTP_USER_AGENT", "")
    risk = guest_risk_score(request)
    _require_captcha(request, risk, captcha_token)
    guest = GuestSession(
        public_id=new_public_id(GuestSession.PUBLIC_ID_PREFIX),
        device_class=device_class(user_agent),
        ip_prefix=ip_prefix(request.META.get("REMOTE_ADDR")) or "",
        ua_family=device_label(user_agent)[:60],
        risk_score=risk,
        expires_at=timezone.now() + GUEST_TTL,
    )
    guest.token_hash = _token_hash(guest_cookie_value(guest))
    guest.save()
    return guest


def refresh_guest(guest: GuestSession) -> GuestSession:
    guest.expires_at = min(timezone.now() + GUEST_TTL, guest.created_at + GUEST_MAX_AGE)
    guest.save(update_fields=["expires_at", "updated_at"])
    return guest


@dataclass(frozen=True)
class MergeResult:
    merged: bool  # False: this guest was already merged (idempotent no-op)
    moved: dict[str, int]  # rows moved per owning app, from core.subjects transfers


@transaction.atomic
def merge_guest_into_user(*, user, guest: GuestSession) -> MergeResult:
    """docs/07 F4: move everything the guest owns to the user, once. Row-locked, so concurrent calls are safe."""
    guest = GuestSession.objects.select_for_update().get(pk=guest.pk)
    if guest.merged_into_id is not None:
        return MergeResult(merged=False, moved={})
    moved = transfer_subject(Subject(SubjectType.GUEST, guest.pk), Subject(SubjectType.USER, user.pk))
    guest.merged_into = user
    guest.merged_at = timezone.now()
    guest.save(update_fields=["merged_into", "merged_at", "updated_at"])
    record_audit(
        action="guest.merged",
        target_type="accounts.guestsession",
        target_public_id=guest.public_id,
        actor=user,
        after={"moved": moved},
    )
    return MergeResult(merged=True, moved=moved)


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


RETENTION = timedelta(days=90)  # docs/09 §1: guests 90 d after expiry, session meta 90 d after revoke


def purge_stale_sessions() -> dict[str, int]:
    """docs/09 §1 retention. Idempotent; ConsentRecords are evidence and are never purged here.

    Session meta that was never revoked but not seen for 90 days belongs to a session that expired long ago
    (SESSION_COOKIE_AGE is 14 d), so it goes too. Expired Django sessions are cleared on the same run.
    ponytail: one DELETE per table; chunk it if a single run ever locks too long.
    """
    cutoff = timezone.now() - RETENTION
    stale = UserSessionMeta.objects.filter(
        Q(revoked_at__lt=cutoff) | Q(revoked_at__isnull=True, last_seen_at__lt=cutoff)
    )
    cache.delete_many([_state_key(key_hash) for key_hash in stale.values_list("session_key_hash", flat=True)])
    sessions, _ = stale.delete()
    guests, _ = GuestSession.objects.filter(expires_at__lt=cutoff).delete()
    import_module(settings.SESSION_ENGINE).SessionStore.clear_expired()
    return {"guests": guests, "session_metas": sessions}


def staff_revoke_sessions(*, user, actor, session_id: int | None = None, request=None) -> int:
    """People → Users: staff sign a user out of one session (`session_id`) or all of them (P2-T13)."""
    if user.is_staff and user.pk != actor.pk and not actor.has_perm("accounts.manage_staff"):
        raise DomainError("PERMISSION_DENIED")  # same guard as set_user_status
    metas = UserSessionMeta.objects.filter(user=user)
    if session_id is not None:
        metas = metas.filter(pk=session_id)
    return _revoke(metas, actor=actor, request=request)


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


def record_consent(*, subject: Subject, purpose: str, granted: bool, policy_version: str, source: str) -> ConsentRecord:
    """Appends a ConsentRecord (never updates one). A grant must name the policy version currently in force."""
    if purpose not in ConsentPurpose.values:
        raise DomainError("VALIDATION_ERROR", fields={"purpose": ["invalid_choice"]})
    current = ConsentPolicy.objects.filter(purpose=purpose).values_list("version", flat=True).first()
    if granted and (current is None or policy_version != current):
        raise DomainError("VALIDATION_ERROR", fields={"policy_version": ["not_current"]})
    return ConsentRecord.objects.create(
        subject_type=subject.type,
        subject_id=subject.id,
        purpose=purpose,
        policy_version=policy_version or current or "",
        granted=granted,
        source=source,
    )


def set_consent_policy(*, purpose: str, version: str, actor, request=None) -> ConsentPolicy:
    """Console: publish a new policy version; existing grants against older versions no longer count as current."""
    version = version.strip()
    if purpose not in ConsentPurpose.values or not version or len(version) > 20:
        raise ValidationError({"version": "invalid"})
    policy, _ = ConsentPolicy.objects.get_or_create(purpose=purpose, defaults={"version": version})
    before = {"version": policy.version}
    policy.version = version
    policy.updated_by = actor
    policy.save()
    record_audit(
        action="consent_policy.updated",
        target_type="accounts.consentpolicy",
        target_public_id=purpose,
        actor=actor,
        before=before,
        after={"version": version},
        request=request,
    )
    return policy


@transaction.atomic
def save_captcha_config(*, enabled: bool, site_key: str, secret: str, risk_threshold: int, actor, request=None):
    """Console save (OQ-5, ADR-031): blank secret keeps the stored one; cannot switch on without both keys."""
    config, _ = CaptchaConfig.objects.select_for_update().get_or_create(pk=1)
    site_key, secret = site_key.strip(), secret.strip()
    if not 0 <= risk_threshold <= 100:
        raise ValidationError({"risk_threshold": "invalid"})
    if enabled and not (site_key and (secret or config.has_secret)):
        raise ValidationError({"enabled": "missing_credentials"})
    switch, _ = Switch.objects.get_or_create(name="guest_captcha")
    before = {"enabled": switch.active, "site_key": config.site_key, "risk_threshold": config.risk_threshold}
    config.site_key = site_key
    if secret:
        config.secret_encrypted = crypto.encrypt(secret)
    config.risk_threshold = risk_threshold
    config.updated_by = actor
    config.save()
    switch.active = enabled
    switch.save()
    after = {
        "enabled": enabled,
        "site_key": site_key,
        "risk_threshold": risk_threshold,
        "credentials_changed": bool(secret),
    }
    record_audit(
        action="captcha.updated",
        target_type="accounts.captchaconfig",
        target_public_id="turnstile",
        actor=actor,
        before=before,
        after=after,
        request=request,
    )
    return config


@transaction.atomic
def set_user_status(*, user, status: str, actor, request=None):
    """Staff Active ⇄ Suspended (P2-T13). Suspended users cannot sign in and lose every session at once."""
    if status not in (UserStatus.ACTIVE, UserStatus.SUSPENDED):
        raise DomainError("VALIDATION_ERROR", fields={"status": ["invalid_choice"]})
    if user.pk == actor.pk or (user.is_superuser and not actor.is_superuser):
        raise DomainError("PERMISSION_DENIED")
    if user.is_staff and not actor.has_perm("accounts.manage_staff"):
        raise DomainError("PERMISSION_DENIED")  # admins are managed only in System settings → Admins
    user = User.objects.select_for_update().get(pk=user.pk)
    before = {"status": user.status}
    if user.status == status:
        return user
    user.status = status
    user.is_active = status == UserStatus.ACTIVE  # Django/allauth refuse sign-in and drop sessions when inactive
    user.save(update_fields=["status", "is_active", "updated_at"])
    if status == UserStatus.SUSPENDED:
        _revoke(UserSessionMeta.objects.filter(user=user), actor=actor, request=request)
    record_audit(
        action="user.status_changed",
        target_type="accounts.user",
        target_public_id=user.public_id,
        actor=actor,
        before=before,
        after={"status": status},
        request=request,
    )
    return user


def sync_roles() -> None:
    """Make each staff group hold exactly its docs/09 §3 permissions (those whose model exists yet)."""
    from django.contrib.auth.models import Group, Permission

    from .roles import ROLES

    for name, perms in ROLES.items():
        group, _ = Group.objects.get_or_create(name=name)
        wanted = Q()
        for perm in perms:
            app_label, codename = perm.split(".")
            wanted |= Q(content_type__app_label=app_label, codename=codename)
        group.permissions.set(Permission.objects.filter(wanted) if perms else [])


# Staff (admin) accounts — System settings → Admins. There is no staff sign-up anywhere: only these services
# (used by holders of accounts.manage_staff, with re-auth) create staff. New staff must enrol TOTP on first sign-in.


def _check_staff_change(*, actor, user=None, is_superuser: bool) -> None:
    if (is_superuser or (user is not None and user.is_superuser)) and not actor.is_superuser:
        raise DomainError("PERMISSION_DENIED")  # only a superuser creates, edits or removes superusers


def _last_superuser(user) -> bool:
    return user.is_superuser and not User.objects.filter(is_superuser=True, is_active=True).exclude(pk=user.pk).exists()


def _set_roles(user, roles: list[str]) -> None:
    from django.contrib.auth.models import Group

    from .roles import ROLES

    if not set(roles) <= set(ROLES):
        raise DomainError("VALIDATION_ERROR", fields={"roles": ["invalid_choice"]})
    user.groups.set(Group.objects.filter(name__in=roles))


def _staff_snapshot(user) -> dict:
    return {
        "display_name": user.display_name,
        "roles": sorted(user.groups.values_list("name", flat=True)),
        "is_active": user.is_active,
        "is_superuser": user.is_superuser,
    }


@transaction.atomic
def create_staff(
    *, email: str, display_name: str, password: str, roles: list[str], is_superuser: bool, actor, request=None
):
    _check_staff_change(actor=actor, is_superuser=is_superuser)
    email = User.objects.normalize_email(email.strip())
    if User.objects.filter(email__iexact=email).exists():
        raise DomainError("ALREADY_EXISTS", fields={"email": ["already_exists"]})
    try:
        validate_password(password)
    except ValidationError as exc:
        raise DomainError("VALIDATION_ERROR", fields={"password": list(exc.messages)}) from exc
    user = User.objects.create_user(
        email, password=password, display_name=display_name.strip(), is_staff=True, is_superuser=is_superuser
    )
    _set_roles(user, roles)
    record_audit(
        action="staff.created",
        target_type="accounts.user",
        target_public_id=user.public_id,
        actor=actor,
        after=_staff_snapshot(user),
        request=request,
    )
    return user


@transaction.atomic
def update_staff(
    *,
    user,
    display_name: str,
    roles: list[str],
    is_active: bool,
    is_superuser: bool,
    password: str,
    actor,
    request=None,
):
    """Blank `password` keeps the current one. Nobody can deactivate or demote themselves or the last superuser."""
    user = User.objects.select_for_update().get(pk=user.pk, is_staff=True)
    _check_staff_change(actor=actor, user=user, is_superuser=is_superuser)
    losing_power = (not is_active) or (user.is_superuser and not is_superuser)
    if losing_power and (user.pk == actor.pk or _last_superuser(user)):
        raise DomainError("PERMISSION_DENIED")
    if password:
        try:
            validate_password(password, user)
        except ValidationError as exc:
            raise DomainError("VALIDATION_ERROR", fields={"password": list(exc.messages)}) from exc
        user.set_password(password)
    before = _staff_snapshot(user)
    user.display_name = display_name.strip()
    user.is_active = is_active
    user.status = UserStatus.ACTIVE if is_active else UserStatus.SUSPENDED
    user.is_superuser = is_superuser
    user.save()
    _set_roles(user, roles)
    if not is_active or password:
        _revoke(UserSessionMeta.objects.filter(user=user), actor=actor, request=request)
    after = _staff_snapshot(user) | {"credentials_changed": bool(password)}
    record_audit(
        action="staff.updated",
        target_type="accounts.user",
        target_public_id=user.public_id,
        actor=actor,
        before=before,
        after=after,
        request=request,
    )
    return user


@transaction.atomic
def delete_staff(*, user, actor, request=None) -> None:
    user = User.objects.select_for_update().get(pk=user.pk, is_staff=True)
    _check_staff_change(actor=actor, user=user, is_superuser=False)
    if user.pk == actor.pk or _last_superuser(user):
        raise DomainError("PERMISSION_DENIED")
    record_audit(  # sessions and session meta go with the user (an unknown user id is signed out)
        action="staff.deleted",
        target_type="accounts.user",
        target_public_id=user.public_id,
        actor=actor,
        before=_staff_snapshot(user) | {"email": user.email},
        request=request,
    )
    user.delete()
