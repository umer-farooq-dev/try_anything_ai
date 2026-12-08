from functools import wraps
from urllib.parse import urlencode

from allauth.account.authentication import get_authentication_records
from allauth.account.internal.flows.reauthentication import did_recently_authenticate, suspend_request
from allauth.mfa.models import Authenticator
from allauth.mfa.utils import is_mfa_enabled
from django.conf import settings
from django.contrib.auth import REDIRECT_FIELD_NAME
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from django.urls import reverse
from django.views.decorators.cache import never_cache


def _mfa_verified(request) -> bool:
    return any(record.get("method") == "mfa" for record in get_authentication_records(request))


def staff_required(perm: str | None = None):
    """Every console view: active staff with a TOTP-verified session (+ the docs/09 §3 permission); never cached.

    ADR-004/023: staff without TOTP are sent to enrol; staff whose session was not MFA-verified confirm a code first.
    """

    def decorator(view):
        @wraps(view)
        @never_cache
        def wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path(), reverse("control:login"))
            if not (user.is_active and user.is_staff):
                raise PermissionDenied
            if settings.CONTROL_REQUIRE_MFA and not _mfa_verified(request):
                step = "mfa_reauthenticate" if is_mfa_enabled(user, [Authenticator.Type.TOTP]) else "mfa_activate_totp"
                return redirect(f"{reverse(step)}?{urlencode({REDIRECT_FIELD_NAME: request.get_full_path()})}")
            if perm and not user.has_perm(perm):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator


def reauth_response(request):
    """For conditionally sensitive writes (e.g. LEGAL pages): a redirect to re-authenticate, or None if recent."""
    if request.method == "POST" and not did_recently_authenticate(request):
        return suspend_request(request, reverse("account_reauthenticate"))
    return None


def reauth_required(view):
    """Sensitive console writes (docs/09 §3 "+reauth"): a POST needs a sign-in within the last 10 minutes.

    Otherwise the POST is parked, the user confirms their password/code, and it is replayed (allauth flow).
    """

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.method == "POST" and not did_recently_authenticate(request):
            return suspend_request(request, reverse("account_reauthenticate"))
        return view(request, *args, **kwargs)

    return wrapped
