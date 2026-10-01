from datetime import timedelta

import waffle
from django.conf import settings
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .enums import ConsentPurpose, LoginProvider
from .models import CaptchaConfig, ConsentPolicy, ConsentRecord, LoginProviderConfig, User, UserSessionMeta
from .roles import MATRIX, ROLES


def users(search: str = ""):
    """Console users list, newest first; `search` matches email or display name."""
    rows = User.objects.order_by("-created_at", "-id")
    if search := search.strip():
        rows = rows.filter(Q(email__icontains=search) | Q(display_name__icontains=search))
    return rows


def staff_users():
    """System settings → Admins: every staff account with its roles, newest first."""
    from allauth.mfa.models import Authenticator

    totp = Authenticator.objects.filter(user=OuterRef("pk"), type=Authenticator.Type.TOTP)
    return (
        User.objects.filter(is_staff=True)
        .annotate(has_totp=Exists(totp))
        .prefetch_related("groups")
        .order_by("-created_at", "-id")
    )


def captcha_settings() -> dict:
    """Console view of the Turnstile setup; the secret itself is never returned."""
    config = CaptchaConfig.objects.filter(pk=1).first() or CaptchaConfig()
    return {"config": config, "enabled": waffle.switch_is_active("guest_captcha")}


def current_consent(subject, purpose: str) -> ConsentRecord | None:
    """docs/04 §2: the latest record for (subject, purpose) is the current state."""
    return (
        ConsentRecord.objects.filter(subject_type=subject.type, subject_id=subject.id, purpose=purpose)
        .order_by("-created_at", "-id")
        .first()
    )


def consent_policies() -> dict[str, str]:
    return dict(ConsentPolicy.objects.values_list("purpose", "version"))


def consent_state(subject) -> list[dict]:
    """Every purpose with the subject's latest decision; `up_to_date` = granted against the version in force."""
    latest = {
        record.purpose: record
        for record in ConsentRecord.objects.filter(subject_type=subject.type, subject_id=subject.id)
        .order_by("purpose", "-created_at", "-id")
        .distinct("purpose")
    }
    policies = consent_policies()
    state = []
    for purpose in ConsentPurpose.values:
        record = latest.get(purpose)
        current_version = policies.get(purpose)
        state.append(
            {
                "purpose": purpose,
                "granted": record.granted if record else None,  # None = never asked
                "policy_version": record.policy_version if record else None,
                "current_policy_version": current_version,
                "up_to_date": bool(record and record.granted and record.policy_version == current_version),
                "recorded_at": record.created_at if record else None,
            }
        )
    return state


def active_sessions(user):
    """Sessions a user can see and revoke: not revoked, seen within the session lifetime; newest first."""
    since = timezone.now() - timedelta(seconds=settings.SESSION_COOKIE_AGE)
    return UserSessionMeta.objects.filter(user=user, revoked_at__isnull=True, last_seen_at__gte=since).order_by(
        "-last_seen_at"
    )


def consent_history(subject):
    """Every ConsentRecord of a subject, newest first (append-only evidence)."""
    return ConsentRecord.objects.filter(subject_type=subject.type, subject_id=subject.id).order_by("-created_at", "-id")


def roles_matrix() -> list[dict]:
    """docs/09 §3 as seeded: per matrix row, each role's access — "full", "partial" or "" (none)."""
    rows = []
    for key, perms in MATRIX.items():
        cells = []
        for granted in map(set, ROLES.values()):
            held = granted & set(perms)
            cells.append("full" if held == set(perms) else "partial" if held else "")
        rows.append({"key": key, "cells": cells})
    return rows


def login_providers() -> list[LoginProviderConfig]:
    """One config per supported provider, unsaved defaults for ones never configured (console list)."""
    saved = {config.provider: config for config in LoginProviderConfig.objects.all()}
    return [saved.get(provider, LoginProviderConfig(provider=provider)) for provider in LoginProvider.values]


def enabled_login_providers() -> list[LoginProviderConfig]:
    return list(LoginProviderConfig.objects.filter(enabled=True).exclude(client_id="").exclude(secret_encrypted=""))
