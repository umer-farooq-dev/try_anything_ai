"""P5-T12 (Pixio): pricing page, account dashboard / billing / checkout return. Every number comes from the
plans the founder publishes in the console; access decisions from `entitlements.decide`."""

import uuid
from functools import wraps

from allauth.account.internal.flows.reauthentication import did_recently_authenticate, suspend_request
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_POST

from apps.billing import selectors as billing_selectors
from apps.billing import services as billing
from apps.core.exceptions import DomainError
from apps.core.subjects import get_subject
from apps.localization import selectors as l10n
from apps.subscriptions import selectors as subscriptions
from apps.subscriptions.enums import FeatureType
from apps.subscriptions.services import entitlements


def _language(request) -> str:
    return request.locale.language.code


def _languages(request) -> list[str]:
    return list(dict.fromkeys([_language(request), l10n.defaults()[0]]))


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=_language(request), **params))


def _error(request, error: DomainError) -> None:
    codes = [code for values in error.fields.values() for code in values]
    key = f"site.billing.error.{(codes[0] if codes else error.code).lower()}"
    text = l10n.t(key, language=_language(request))
    _say(request, messages.ERROR, key if text != key else "site.billing.error.generic")


def reauth_required(view):
    """Cancelling or changing a paid plan needs a sign-in within 10 minutes (docs/05 §2.9 "+reauth")."""

    @wraps(view)
    def wrapped(request, *args, **kwargs):
        if request.method == "POST" and not did_recently_authenticate(request):
            return suspend_request(request, reverse("account_reauthenticate"))
        return view(request, *args, **kwargs)

    return wrapped


def feature_text(language: str, data_type: str, value: dict, reset_period: str) -> str:
    """'10 per day', 'Unlimited', 'Included', '30 days' — words are translation keys."""
    if data_type == FeatureType.BOOLEAN:
        return l10n.t(f"subscriptions.value.{'enabled' if value.get('enabled') else 'disabled'}", language=language)
    if data_type == FeatureType.DURATION_DAYS:
        return l10n.t("subscriptions.value.days", language=language, days=value.get("days", 0))
    if data_type == FeatureType.COUNT:
        if value.get("unlimited"):
            return l10n.t("subscriptions.value.unlimited", language=language)
        period = l10n.t(f"subscriptions.reset.{reset_period}", language=language)
        return f"{value.get('limit', 0)} {period}"
    return ", ".join(value.get("values", []))


def _plan_rows(plan, language: str) -> list[dict]:
    return [
        {"label": l10n.t(f"subscriptions.feature.{row.feature.key}", language=language),
         "text": feature_text(language, row.feature.data_type, row.value, row.reset_period),
         "included": not (row.value.get("enabled") is False or row.value.get("limit") == 0)}
        for row in plan.current_version.entitlements.all()
    ]  # fmt: skip


@cache_control(private=True)
def pricing(request):
    language = _language(request)
    plans = subscriptions.public_plans(_languages(request))
    current = None
    if request.user.is_authenticated:
        current = subscriptions.active_subscription(request.user.pk)
    context = {
        "plans": [{"plan": plan, "rows": _plan_rows(plan, language)} for plan in plans],
        "current": current,
        "gateway": billing_selectors.public_gateway(),
        "checkout_key": uuid.uuid4(),
    }
    return render(request, "storefront/pages/pricing.html", context)


@require_POST
def choose_plan(request):
    """Pricing page button → provider checkout. Guests sign up first; a subscriber switches plan instead."""
    if not request.user.is_authenticated:
        return redirect(f"{reverse('account_signup')}?next={reverse('website:pricing')}")
    price = request.POST.get("price", "")
    if subscriptions.active_subscription(request.user.pk) is not None:
        return change_plan(request)
    success = request.build_absolute_uri(reverse("website:account_billing_return")) + "?checkout={CHECKOUT_SESSION_ID}"
    try:
        attempt = billing.start_checkout(user=request.user, price_public_id=price,
                                         idempotency_key=request.POST.get("key") or str(uuid.uuid4()),
                                         success_url=success,
                                         cancel_url=request.build_absolute_uri(reverse("website:pricing")))  # fmt: skip
    except DomainError as error:
        _error(request, error)
        return redirect("website:pricing")
    return redirect(attempt.checkout_url)


@login_required
def dashboard(request):
    language = _language(request)
    subject = get_subject(request)
    assert subject is not None  # login_required
    summary = entitlements.summary(subject=subject)
    version = summary["plan_version"]
    features: list[dict] = []
    if version is not None:
        subscriptions.localize_plans([version.plan], _languages(request))
        types = {key: row.feature.data_type for key, row in subscriptions.version_entitlements(version).items()}
        features = [
            {"label": l10n.t(f"subscriptions.feature.{key}", language=language), "decision": decision,
             "text": feature_text(language, types[key], decision.value, decision.reset_period),
             "percent": min(100, round(100 * (decision.used + decision.reserved) / decision.limit))
             if decision.limit else (0 if decision.unlimited or types[key] != FeatureType.COUNT else 100)}
            for key, decision in summary["features"].items()
        ]  # fmt: skip
    context = {
        "active": "dashboard",
        "plan": version.plan if version else None,
        "features": features,
        "subscription": subscriptions.active_subscription(request.user.pk),
    }
    return render(request, "storefront/account/dashboard.html", context)


@login_required
def account_billing(request):
    context = {
        "active": "billing",
        "subscription": subscriptions.active_subscription(request.user.pk),
        "history": subscriptions.user_subscriptions(request.user.pk)[:10],
        "invoices": billing_selectors.user_invoices(request.user)[:24],
        "can_manage": billing_selectors.has_customer(request.user),
    }
    return render(request, "storefront/account/billing.html", context)


@login_required
@require_POST
@reauth_required
def cancel(request):
    try:
        billing.cancel_subscription(user=request.user)
    except DomainError as error:
        _error(request, error)
    else:
        _say(request, messages.SUCCESS, "site.billing.canceled")
    return redirect("website:account_billing")


@login_required
@require_POST
def resume(request):
    try:
        billing.resume_subscription(user=request.user)
    except DomainError as error:
        _error(request, error)
    else:
        _say(request, messages.SUCCESS, "site.billing.resumed")
    return redirect("website:account_billing")


@login_required
@require_POST
@reauth_required
def change_plan(request):
    try:
        billing.change_subscription(user=request.user, price_public_id=request.POST.get("price", ""))
    except DomainError as error:
        _error(request, error)
        return redirect("website:pricing")
    _say(request, messages.SUCCESS, "site.billing.changed")
    return redirect("website:account_billing")


@login_required
@require_POST
def portal(request):
    try:
        url = billing.portal_url(user=request.user,
                                 return_url=request.build_absolute_uri(reverse("website:account_billing")))  # fmt: skip
    except DomainError as error:
        _error(request, error)
        return redirect("website:account_billing")
    return redirect(url)


@login_required
def billing_return(request):
    """After the provider's checkout: we wait for its webhook (docs/07 F7), the page polls /me/entitlements."""
    return render(request, "storefront/account/billing_return.html", {"active": "billing"})


@cache_control(public=True, max_age=3600)
def gateway_logo(request, provider):
    config = billing_selectors.gateways().filter(provider=provider, enabled=True).first()
    if config is None or not config.image_png:
        raise Http404
    return HttpResponse(bytes(config.image_png), content_type="image/png")
