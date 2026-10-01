"""Customer account pages (docs/08 §3: account/security, account/privacy) — Pixio, signed-in users only."""

from allauth.mfa.utils import is_mfa_enabled
from allauth.socialaccount.adapter import get_adapter as get_social_adapter
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ObjectDoesNotExist
from django.http import Http404
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.accounts import selectors as accounts_selectors
from apps.accounts import services as accounts_services
from apps.accounts.enums import ConsentSource
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.subjects import Subject
from apps.localization import selectors as l10n


def _say(request, level, key):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code))


@login_required
def security(request):
    current = accounts_services.session_key_hash(request.session.session_key or "")
    context = {
        "active": "security",
        "sessions": accounts_selectors.active_sessions(request.user),
        "current_hash": current,
        "google_available": bool(get_social_adapter().list_apps(request, provider="google")),
        "google_connected": request.user.socialaccount_set.filter(provider="google").exists(),
        "mfa_enabled": is_mfa_enabled(request.user),
        "has_password": request.user.has_usable_password(),
    }
    return render(request, "storefront/account/security.html", context)


@login_required
@require_POST
def revoke_session(request, session_id):
    try:
        accounts_services.revoke_session(request.user, session_id, actor=request.user, request=request)
    except ObjectDoesNotExist as exc:
        raise Http404 from exc  # someone else's session: never reveal it exists (docs/05 §1.3)
    _say(request, messages.SUCCESS, "site.account.session_revoked")
    return redirect("website:account_security")


@login_required
@require_POST
def revoke_other_sessions(request):
    accounts_services.revoke_other_sessions(request)
    _say(request, messages.SUCCESS, "site.account.others_revoked")
    return redirect("website:account_security")


@login_required
def privacy(request):
    subject = Subject(SubjectType.USER, request.user.pk)  # signed in (login_required)
    if request.method == "POST":
        purpose = request.POST.get("purpose", "")
        granted = request.POST.get("granted") == "on"
        current = accounts_selectors.consent_policies().get(purpose, "")
        try:
            accounts_services.record_consent(
                subject=subject, purpose=purpose, granted=granted, policy_version=current, source=ConsentSource.WEB
            )
        except DomainError:
            _say(request, messages.ERROR, "site.privacy.not_available")
        else:
            _say(request, messages.SUCCESS, "site.privacy.saved")
        return redirect("website:account_privacy")
    return render(
        request,
        "storefront/account/privacy.html",
        {"consents": accounts_selectors.consent_state(subject), "active": "privacy"},
    )
