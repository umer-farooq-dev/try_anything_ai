from django.contrib import messages
from django.contrib.auth.views import LoginView, LogoutView
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import formats, timezone

from apps.accounts import selectors as accounts_selectors
from apps.accounts import services as accounts_services
from apps.accounts.enums import ConsentPurpose
from apps.core import health
from apps.core.selectors import audit_events
from apps.localization import selectors as l10n

from .access import staff_required
from .forms import CaptchaForm, ConsentPolicyForm, LoginProviderForm


class ControlLoginView(LoginView):
    # ponytail: plain Django password login for staff until allauth + mandatory TOTP land in P2-T10.
    template_name = "control/auth/login.html"
    redirect_authenticated_user = True
    next_page = "control:dashboard"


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


@staff_required("accounts.change_captchaconfig")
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
