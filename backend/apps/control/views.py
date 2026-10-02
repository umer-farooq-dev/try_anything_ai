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
from apps.accounts.roles import ROLES
from apps.affiliate import selectors as affiliate_selectors
from apps.core import health
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.selectors import audit_events
from apps.core.subjects import Subject
from apps.localization import selectors as l10n

from .access import reauth_required, staff_required
from .forms import CaptchaForm, ConsentPolicyForm, LoginProviderForm, StaffForm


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


@staff_required("accounts.view_user")
def user_detail(request, public_id):
    """People → Users → one user: status, sessions (revoke) and consent decisions + history (P2-T13)."""
    target = get_object_or_404(accounts_selectors.users(), public_id=public_id)
    context = {"target": target, "sessions": None, "consents": None, "consent_history": None}
    if request.user.has_perm("accounts.view_usersessionmeta"):
        context["sessions"] = accounts_selectors.active_sessions(target)
    if request.user.has_perm("accounts.view_consentrecord"):
        subject = Subject(SubjectType.USER, target.pk)
        context["consents"] = accounts_selectors.consent_state(subject)
        context["consent_history"] = accounts_selectors.consent_history(subject)[:50]
    return render(request, "control/pages/user_detail.html", context)


@staff_required("accounts.change_usersessionmeta")
@require_POST
def user_revoke_sessions(request, public_id):
    """One session (`session` in the form) or, without it, every session of the user."""
    target = get_object_or_404(accounts_selectors.users(), public_id=public_id)
    session_id = request.POST.get("session")
    language = request.locale.language.code
    try:
        accounts_services.staff_revoke_sessions(
            user=target,
            session_id=int(session_id) if session_id and session_id.isdigit() else None,
            actor=request.user,
            request=request,
        )
    except DomainError:
        messages.error(request, l10n.t("control.users.not_allowed", language=language))
    else:
        messages.success(request, l10n.t("control.users.sessions_revoked", language=language))
    return redirect("control:user_detail", public_id=target.public_id)


@staff_required("accounts.manage_staff")
def roles(request):
    """System settings → Roles: the docs/09 §3 permission matrix, read-only (roles change in code + migrate)."""
    return render(
        request, "control/pages/roles.html", {"roles": list(ROLES), "rows": accounts_selectors.roles_matrix()}
    )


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


@staff_required("accounts.manage_staff")
def admins(request):
    """System settings → Admins: staff accounts. Staff are only ever created here (there is no admin sign-up)."""
    return render(request, "control/pages/admins.html", {"admins": accounts_selectors.staff_users()})


def _staff_form_page(request, form, *, target=None, error_key=None, field_errors=None):
    context = {
        "form": form,
        "target": target,
        "roles": list(ROLES),
        "error_key": error_key,
        "field_errors": field_errors or {},
        "selected_roles": form.data.getlist("roles")
        if form.is_bound
        else (list(target.groups.values_list("name", flat=True)) if target else []),
    }
    return render(request, "control/pages/admin_form.html", context)


def _domain_error_key(error: DomainError) -> str:
    if error.code == "ALREADY_EXISTS":
        return "control.admins.email_taken"
    if error.code == "PERMISSION_DENIED":
        return "control.admins.not_allowed"
    return "control.admins.invalid"


@staff_required("accounts.manage_staff")
@reauth_required
def admin_new(request):
    form = StaffForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        if not data["password"]:
            return _staff_form_page(request, form, error_key="control.admins.password_required")
        try:
            accounts_services.create_staff(
                email=data["email"],
                display_name=data["display_name"],
                password=data["password"],
                roles=data["roles"],
                is_superuser=data["is_superuser"],
                actor=request.user,
                request=request,
            )
        except DomainError as error:
            return _staff_form_page(request, form, error_key=_domain_error_key(error), field_errors=error.fields)
        messages.success(request, l10n.t("control.admins.created", language=request.locale.language.code))
        return redirect("control:admins")
    if request.method == "POST":
        return _staff_form_page(request, form, error_key="control.admins.invalid")
    return _staff_form_page(request, form)


@staff_required("accounts.manage_staff")
@reauth_required
def admin_edit(request, public_id):
    target = get_object_or_404(accounts_selectors.staff_users(), public_id=public_id)
    if request.method == "POST":
        data = request.POST.copy()
        data["email"] = target.email  # the sign-in email is fixed once the account exists
        form = StaffForm(data)
        if form.is_valid():
            data = form.cleaned_data
            try:
                accounts_services.update_staff(
                    user=target,
                    display_name=data["display_name"],
                    roles=data["roles"],
                    is_active=data["is_active"],
                    is_superuser=data["is_superuser"],
                    password=data["password"],
                    actor=request.user,
                    request=request,
                )
            except DomainError as error:
                return _staff_form_page(
                    request, form, target=target, error_key=_domain_error_key(error), field_errors=error.fields
                )
            messages.success(request, l10n.t("control.admins.updated", language=request.locale.language.code))
            return redirect("control:admins")
        return _staff_form_page(request, form, target=target, error_key="control.admins.invalid")
    initial = {
        "email": target.email,
        "display_name": target.display_name,
        "is_superuser": target.is_superuser,
        "is_active": target.is_active,
    }
    return _staff_form_page(request, StaffForm(initial=initial), target=target)


@staff_required("accounts.manage_staff")
@reauth_required
@require_POST
def admin_delete(request, public_id):
    target = get_object_or_404(accounts_selectors.staff_users(), public_id=public_id)
    try:
        accounts_services.delete_staff(user=target, actor=request.user, request=request)
    except DomainError:
        messages.error(request, l10n.t("control.admins.not_allowed", language=request.locale.language.code))
    else:
        messages.success(request, l10n.t("control.admins.deleted", language=request.locale.language.code))
    return redirect("control:admins")


REPORT_WINDOWS = (7, 30, 90)


@staff_required("affiliate.view_affiliateclick")
def affiliate_clicks(request):
    """Reports → Affiliate clicks (P4-T09): outbound Buy clicks per brand, shop domain, country and day."""
    days = int(request.GET["days"]) if request.GET.get("days", "").isdigit() else 30
    days = days if days in REPORT_WINDOWS else 30
    report = affiliate_selectors.click_report(days)
    tables = [
        ("control.clicks.by_brand", report["by_brand"], "name"),
        ("control.clicks.by_domain", report["by_domain"], "destination_domain"),
        ("control.clicks.by_country", report["by_country"], "country"),
        ("control.clicks.by_day", report["by_day"], "day"),
    ]
    context = {"report": report, "tables": tables, "days": days, "windows": REPORT_WINDOWS}
    return render(request, "control/pages/reports/affiliate_clicks.html", context)
