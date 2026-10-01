from allauth.account.views import LoginView as AllauthLoginView
from django.contrib import messages
from django.contrib.auth.views import LogoutView
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import formats, timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from apps.accounts import selectors as accounts_selectors
from apps.accounts import services as accounts_services
from apps.accounts.enums import ConsentPurpose, UserStatus
from apps.core import health
from apps.core.exceptions import DomainError
from apps.core.selectors import audit_events
from apps.localization import selectors as l10n

from .access import reauth_required, staff_required
from .forms import CaptchaForm, ConsentPolicyForm, LoginProviderForm


class ControlLoginView(AllauthLoginView):
    """Staff sign-in on the Rizz page, through allauth: login rate limits and the TOTP stage apply (ADR-004)."""

    template_name = "control/auth/login.html"
    success_url = reverse_lazy("control:dashboard")


class ControlLogoutView(LogoutView):
    next_page = "control:login"

    def post(self, request, *args, **kwargs):
        accounts_services.end_current_session(request)
        return super().post(request, *args, **kwargs)


@staff_required()
def dashboard(request):
    return render(request, "control/pages/dashboard.html", {"summary": l10n.summary()})


@staff_required()
def status(request):
    checked_at = formats.date_format(timezone.localtime(), "DATETIME_FORMAT")
    return render(request, "control/pages/status.html", {"checks": health.readiness(), "checked_at": checked_at})


@staff_required("core.view_auditevent")
def activity(request):
    page = Paginator(audit_events(), 25).get_page(request.GET.get("page"))
    return render(request, "control/pages/activity.html", {"events": page})


@staff_required("accounts.change_loginproviderconfig")
@reauth_required
def login_providers(request):
    """System settings → third-party sign-in (ADR-031). ponytail: re-auth before saving arrives with P2-T10."""
    errors: dict[str, str] = {}
    if request.method == "POST":
        form = LoginProviderForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                accounts_services.save_login_provider(
                    data["provider"],
                    enabled=data["enabled"],
                    client_id=data["client_id"],
                    secret=data["secret"],
                    actor=request.user,
                    request=request,
                )
            except ValidationError:
                errors[data["provider"]] = "control.login_providers.missing_credentials"
            else:
                saved = l10n.t("control.login_providers.saved", language=request.locale.language.code)
                messages.success(request, saved)
                return redirect("control:login_providers")
        else:
            errors[request.POST.get("provider", "")] = "control.login_providers.invalid"
    providers = [
        {
            "config": config,
            "error": errors.get(config.provider),
            "callback_url": request.build_absolute_uri(reverse(f"{config.provider}_callback")),
        }
        for config in accounts_selectors.login_providers()
    ]
    return render(request, "control/pages/login_providers.html", {"providers": providers})


@staff_required("accounts.view_user")
def users(request):
    """People → Users: everyone with an account; Active ⇄ Suspended toggle (P2-T13; self-service deletion is OQ-12)."""
    search = request.GET.get("q", "")
    page = Paginator(accounts_selectors.users(search), 25).get_page(request.GET.get("page"))
    return render(request, "control/pages/users.html", {"users": page, "search": search})


@staff_required("accounts.change_user")
@require_POST
def user_status(request, public_id):
    target = get_object_or_404(accounts_selectors.users(), public_id=public_id)
    status = UserStatus.ACTIVE if request.POST.get("active") else UserStatus.SUSPENDED
    try:
        accounts_services.set_user_status(user=target, status=status, actor=request.user, request=request)
    except DomainError:
        messages.error(request, l10n.t("control.users.not_allowed", language=request.locale.language.code))
    else:
        key = "control.users.activated" if status == UserStatus.ACTIVE else "control.users.suspended"
        messages.success(request, l10n.t(key, language=request.locale.language.code, email=target.email))
    next_url = request.POST.get("next", "")
    safe = url_has_allowed_host_and_scheme(next_url, {request.get_host()}, require_https=request.is_secure())
    return redirect(next_url if safe and next_url else "control:users")


@staff_required("accounts.change_captchaconfig")
@reauth_required
def bot_protection(request):
    """System settings → Cloudflare Turnstile for risky guests (OQ-5, ADR-031)."""
    error = None
    if request.method == "POST":
        form = CaptchaForm(request.POST)
        if form.is_valid():
            try:
                accounts_services.save_captcha_config(**form.cleaned_data, actor=request.user, request=request)
            except ValidationError:
                error = "control.bot_protection.missing_credentials"
            else:
                saved = l10n.t("control.bot_protection.saved", language=request.locale.language.code)
                messages.success(request, saved)
                return redirect("control:bot_protection")
        else:
            error = "control.bot_protection.invalid"
    return render(
        request, "control/pages/bot_protection.html", {**accounts_selectors.captcha_settings(), "error": error}
    )


@staff_required("accounts.change_consentpolicy")
@reauth_required
def consent_policies(request):
    """System settings → the policy version each consent purpose is granted against (P2-T07)."""
    error_purpose = None
    if request.method == "POST":
        form = ConsentPolicyForm(request.POST)
        if form.is_valid():
            accounts_services.set_consent_policy(**form.cleaned_data, actor=request.user, request=request)
            saved = l10n.t("control.consent_policies.saved", language=request.locale.language.code)
            messages.success(request, saved)
            return redirect("control:consent_policies")
        error_purpose = request.POST.get("purpose")
    versions = accounts_selectors.consent_policies()
    rows = [
        {"purpose": purpose, "version": versions.get(purpose, ""), "error": purpose == error_purpose}
        for purpose in ConsentPurpose.values
    ]
    return render(request, "control/pages/consent_policies.html", {"rows": rows})
