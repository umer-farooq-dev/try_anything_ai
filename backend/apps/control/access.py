from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.views.decorators.cache import never_cache


def staff_required(perm: str | None = None):
    """Every console view: active staff (+ the docs/09 §3 permission when given); never cached (ADR-023).

    ponytail: MFA enforcement and re-auth arrive with allauth in P2-T10; until then staff sign in with a password.
    """

    def decorator(view):
        @wraps(view)
        @never_cache
        def wrapped(request, *args, **kwargs):
            user = request.user
            if not user.is_authenticated:
                return redirect_to_login(request.get_full_path(), reverse("control:login"))
            if not (user.is_active and user.is_staff) or (perm and not user.has_perm(perm)):
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return wrapped

    return decorator
