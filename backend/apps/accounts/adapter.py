"""allauth adapter (ADR-004). Adapter hooks are the only place signals-style side effects are allowed (docs/13)."""

from allauth.account.adapter import DefaultAccountAdapter
from allauth.core import ratelimit
from allauth.core.exceptions import ImmediateHttpResponse
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from apps.content import services as content_services
from apps.content.emails import ALLAUTH_EMAILS
from apps.core.services import ip_prefix
from apps.localization import selectors as l10n

from . import services
from .models import User


def _recipient_language(user, request) -> str:
    """The user's language if still enabled; else the viewer's (no account yet); else the site default."""
    enabled = l10n.languages()
    if user is not None and user.locale in enabled:
        return user.locale
    if user is None and getattr(request, "locale", None) is not None:
        return request.locale.language.code
    return l10n.defaults()[0]


class AccountAdapter(DefaultAccountAdapter):
    def get_client_ip(self, request):
        # Rate limits count per IP prefix (IPv4 /24, IPv6 /48), never the full address (docs/05 §1.9).
        ip = super().get_client_ip(request)
        return ip_prefix(ip) or ip

    def pre_authenticate(self, request, **credentials):
        # allauth reports an exceeded login limit as a form error; docs/05 §1.9 wants 429.
        try:
            super().pre_authenticate(request, **credentials)
        except ValidationError as exc:
            raise ImmediateHttpResponse(ratelimit.respond_429(request)) from exc

    def post_login(self, request, user, **kwargs):
        # docs/07 F4: a guest who signs up or signs in keeps what they did as a guest.
        response = super().post_login(request, user, **kwargs)
        if user.is_staff:
            request.session.set_expiry(settings.STAFF_SESSION_AGE)  # docs/09 §4: staff sessions last 12 h
        guest = services.guest_from_cookie(request.COOKIES.get(services.GUEST_COOKIE))
        if guest is not None:
            services.merge_guest_into_user(user=user, guest=guest)
        if services.GUEST_COOKIE in request.COOKIES:
            response.delete_cookie(services.GUEST_COOKIE, samesite="Lax")
        return response

    def send_mail(self, template_prefix, email, context):
        """Every account email comes from content.EmailTemplate in the recipient's language (P2-T15, ADR-026)."""
        mapping = ALLAUTH_EMAILS.get(template_prefix)
        if mapping is None:  # flows we do not use (login codes, passkeys) keep allauth's text
            return super().send_mail(template_prefix, email, context)
        key, link_field = mapping
        user = context.get("user") or User.objects.filter(email__iexact=email).first()
        language = _recipient_language(user, self.request)
        provider = context.get("provider")
        values = {
            "site_name": l10n.t("site.name", language=language),
            "name": (user.display_name or user.email) if user else email,
            "link": str(context.get(link_field, "")) if link_field else "",
            "provider": str(getattr(provider, "name", provider or "")),
        }
        content_services.send_email(key=key, to=email, language=language, values=values)

    def logout(self, request):
        services.end_current_session(request)
        super().logout(request)

    def confirm_email(self, request, email_address):
        confirmed = super().confirm_email(request, email_address)
        user = email_address.user
        if confirmed and email_address.email.lower() == user.email.lower() and user.email_verified_at is None:
            user.email_verified_at = timezone.now()
            user.save(update_fields=["email_verified_at", "updated_at"])
        return confirmed
