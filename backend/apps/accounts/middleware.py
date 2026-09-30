from django.contrib.auth import logout

from . import services


class GuestMiddleware:
    """ADR-005: a request without a signed-in user but with a valid `ta_guest` cookie is a guest subject."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.guest = None
        if not request.user.is_authenticated:
            request.guest = services.guest_from_cookie(request.COOKIES.get(services.GUEST_COOKIE))
        return self.get_response(request)


class SessionMetaMiddleware:
    """Keeps UserSessionMeta current and ends sessions revoked from another device (ADR-004)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.session.session_key:
            if not services.touch_session(request):
                logout(request)  # flushes (deletes) the Django session; this request continues signed out
        return self.get_response(request)
