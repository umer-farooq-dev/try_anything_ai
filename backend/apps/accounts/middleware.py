from django.contrib.auth import logout

from . import services


class SessionMetaMiddleware:
    """Keeps UserSessionMeta current and ends sessions revoked from another device (ADR-004)."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and request.session.session_key:
            if not services.touch_session(request):
                logout(request)  # flushes (deletes) the Django session; this request continues signed out
        return self.get_response(request)
