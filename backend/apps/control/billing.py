"""Control console → Plans (P5-T05) and Billing (P5-T10): plan drafts/preview/publish, prices, payment gateways
(ADR-031: secrets write-only), subscriptions, invoices and refunds. Labels and errors are translation keys."""

from datetime import datetime

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.billing import selectors as billing_selectors
from apps.billing import services as billing
from apps.billing.enums import InvoiceStatus, Provider
from apps.catalog import selectors as catalog
from apps.core.enums import SubjectType
from apps.core.exceptions import DomainError
from apps.core.subjects import Subject
from apps.localization import selectors as l10n
from apps.subscriptions import selectors as subscriptions
from apps.subscriptions.enums import Audience, FeatureType, Interval, PlanStatus, ResetPeriod, SubscriptionStatus
from apps.subscriptions.services import entitlements, plans

from .access import reauth_required, staff_required
from .catalog import _translation_tab

User = get_user_model()


def _say(request, level, key, **params):
    messages.add_message(request, level, l10n.t(key, language=request.locale.language.code, **params))


def _error_key(error: DomainError) -> str:
    codes = [code for values in error.fields.values() for code in values]
    key = f"control.billing.error.{(codes[0] if codes else error.code).lower()}"
    return key if l10n.t(key, language=l10n.defaults()[0]) != key else "control.billing.error.invalid"


def _int(value, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


# --- Plans


@staff_required("subscriptions.view_plan")
def plan_list(request):
    return render(request, "control/pages/plans/list.html", {"plans": subscriptions.console_plans()})


@staff_required("subscriptions.add_plan")
def plan_new(request):
    error, data = None, request.POST
    if request.method == "POST":
        try:
            plan = plans.save_plan(code=data.get("code", "").strip().lower(), name=data.get("name", ""),
                                   tagline=data.get("tagline", ""), bullets=data.get("bullets", ""),
                                   audience=Audience.PAID, is_public="is_public" in data,
                                   rank=_int(data.get("rank")), trial_days=_int(data.get("trial_days")),
                                   actor=request.user, request=request)  # fmt: skip
        except DomainError as exc:
            error = _error_key(exc)
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
            return redirect("control:plan_detail", public_id=plan.public_id)
    return render(request, "control/pages/plans/new.html", {"error": error, "data": data})


@staff_required("subscriptions.view_plan")
def plan_detail(request, public_id):
    plan = subscriptions.console_plan(public_id)
    if plan is None:
        raise Http404
    error = None
    if request.method == "POST":
        if not request.user.has_perm("subscriptions.change_plan"):
            raise Http404
        data = request.POST
        try:
            plans.save_plan(plan=plan, name=data.get("name", ""), tagline=data.get("tagline", ""),
                            bullets=data.get("bullets", ""), is_public="is_public" in data, rank=_int(data.get("rank")),
                            trial_days=_int(data.get("trial_days")), status=data.get("status", plan.status),
                            actor=request.user, request=request)  # fmt: skip
        except DomainError as exc:
            error = _error_key(exc)
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
            return redirect("control:plan_detail", public_id=plan.public_id)
    context = {
        "plan": plan,
        "versions": plan.versions.order_by("-version"),
        "draft": subscriptions.draft_version(plan),
        "current_rows": _rows(plan.current_version) if plan.current_version else [],
        "prices": plan.prices.order_by("status", "interval", "amount"),
        "currencies": [c for c in l10n.console_currencies() if c.enabled],
        "intervals": Interval.values,
        "statuses": PlanStatus.values,
        "gateway": billing.active_gateway(),
        "error": error,
        "translation": _translation_tab(request, "plan", plan),
    }
    return render(request, "control/pages/plans/detail.html", context)


@staff_required("subscriptions.change_planversion")
@require_POST
def plan_draft(request, public_id):
    plan = subscriptions.console_plan(public_id)
    if plan is None:
        raise Http404
    draft = plans.new_draft(plan=plan, actor=request.user, request=request)
    return redirect("control:plan_version", public_id=draft.public_id)


def _rows(version) -> list[dict]:
    """Every feature with this version's value (or none) for the editor and read-only views."""
    present = subscriptions.version_entitlements(version)
    rows = []
    for key, feature in subscriptions.features().items():
        row = present.get(key)
        rows.append(
            {
                "key": key,
                "type": feature.data_type,
                "row": row,
                "value": row.value if row else {},
                "reset": row.reset_period if row else ResetPeriod.NONE,
            }
        )
    return rows


def _preview(request, version) -> dict | None:
    """Preview as a user (by email) or as a guest, optionally for a date (P5-T05)."""
    who, when = request.GET.get("as", ""), request.GET.get("at", "")
    if not who:
        return None
    if who == "guest":
        subject = Subject(SubjectType.GUEST, 0)
    else:
        user = User.objects.filter(email__iexact=who.strip()).first()
        if user is None:
            return {"error": "control.plans.preview_no_user"}
        subject = Subject(SubjectType.USER, user.pk)
    at = None
    if when:
        try:
            at = timezone.make_aware(datetime.fromisoformat(when))
        except ValueError:
            return {"error": "control.plans.preview_bad_date"}
    summary = entitlements.summary(subject=subject, at=at, version=version)
    plans.mark_previewed(version=version)
    actual = entitlements.summary(subject=subject, at=at)
    return {"features": summary["features"], "actual_version": actual["plan_version"], "who": who, "at": when}


@staff_required("subscriptions.view_planversion")
def plan_version(request, public_id):
    version = subscriptions.console_version(public_id)
    if version is None:
        raise Http404
    preview = _preview(request, version)
    version.refresh_from_db()
    context = {
        "version": version,
        "plan": version.plan,
        "rows": _rows(version),
        "resets": ResetPeriod.values,
        "brand_rows": version.brand_access.select_related("brand").order_by("brand__name"),
        "category_rows": version.category_access.select_related("category").order_by("category__path"),
        "brands": catalog.console_brands("", ""),
        "categories": catalog.console_categories(),
        "preview": preview,
        "editable": version.status == "DRAFT" and request.user.has_perm("subscriptions.change_planversion"),
        "count_type": FeatureType.COUNT,
    }
    return render(request, "control/pages/plans/version.html", context)


@staff_required("subscriptions.change_planversion")
@require_POST
def plan_version_edit(request, public_id):
    version = subscriptions.console_version(public_id)
    if version is None:
        raise Http404
    data, action = request.POST, request.POST.get("action", "")
    try:
        if action == "entitlement":
            raw = {"enabled": "enabled" in data, "unlimited": "unlimited" in data, "limit": data.get("limit"),
                   "days": data.get("days"), "values": data.get("values", "")}  # fmt: skip
            plans.save_entitlement(version=version, feature=data.get("feature", ""), raw=raw,
                                   reset_period=data.get("reset_period", ResetPeriod.NONE), actor=request.user,
                                   request=request)  # fmt: skip
        elif action == "remove_entitlement":
            plans.remove_entitlement(version=version, feature=data.get("feature", ""), actor=request.user,
                                     request=request)  # fmt: skip
        elif action in ("brand", "category"):
            allowed = {"allow": True, "deny": False, "remove": None}.get(data.get("allowed", ""), True)
            if action == "brand":
                brand = catalog.brand(data.get("target", ""))
                if brand is None:
                    raise DomainError("VALIDATION_ERROR", fields={"brand": ["invalid"]})
                plans.set_brand_access(version=version, brand=brand, allowed=allowed, actor=request.user,
                                       request=request)  # fmt: skip
            else:
                category = catalog.category(data.get("target", ""))
                if category is None:
                    raise DomainError("VALIDATION_ERROR", fields={"category": ["invalid"]})
                plans.set_category_access(version=version, category=category, allowed=allowed, actor=request.user,
                                          request=request)  # fmt: skip
        else:
            raise Http404
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
    else:
        _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:plan_version", public_id=version.public_id)


@staff_required("subscriptions.publish_planversion")
@require_POST
@reauth_required
def plan_publish(request, public_id):
    version = subscriptions.console_version(public_id)
    if version is None:
        raise Http404
    try:
        plans.publish_version(plan_version=version, actor=request.user, request=request)
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
        return redirect("control:plan_version", public_id=version.public_id)
    _say(request, messages.SUCCESS, "control.plans.published")
    return redirect("control:plan_detail", public_id=version.plan.public_id)


@staff_required("subscriptions.add_planprice")
@require_POST
@reauth_required
def plan_price_add(request, public_id):
    plan = subscriptions.console_plan(public_id)
    if plan is None:
        raise Http404
    data = request.POST
    try:
        billing.create_price(plan=plan, amount=data.get("amount", ""), currency=data.get("currency", ""),
                             interval=data.get("interval", ""), interval_count=_int(data.get("interval_count"), 1),
                             actor=request.user, request=request)  # fmt: skip
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
    else:
        _say(request, messages.SUCCESS, "control.plans.price_added")
    return redirect("control:plan_detail", public_id=plan.public_id)


@staff_required("subscriptions.change_planprice")
@require_POST
def plan_price_retire(request, public_id, price_id):
    plan = subscriptions.console_plan(public_id)
    price = plan.prices.filter(public_id=price_id).first() if plan else None
    if plan is None or price is None:
        raise Http404
    plans.retire_price(price=price, actor=request.user, request=request)
    _say(request, messages.SUCCESS, "control.plans.price_retired")
    return redirect("control:plan_detail", public_id=plan.public_id)


# --- System settings → Payment gateways (Super Admin + re-auth, ADR-031)


@staff_required("billing.change_gatewayconfig")
@reauth_required
def gateways(request):
    config = billing.gateway(Provider.STRIPE)
    error = None
    if request.method == "POST" and request.POST.get("action") == "check":
        ok, message = billing.check_gateway(provider=config.provider, actor=request.user, request=request)
        _say(request, messages.SUCCESS if ok else messages.ERROR,
             "control.payments.check_ok" if ok else "control.payments.check_failed", detail=message)  # fmt: skip
        return redirect("control:payment_gateways")
    if request.method == "POST":
        data = request.POST
        try:
            billing.save_gateway(
                provider=config.provider, enabled=data.get("enabled") == "1", mode=data.get("mode", ""),
                title=data.get("title", ""), publishable_key=data.get("publishable_key", ""),
                secret=data.get("secret", ""), webhook_secret=data.get("webhook_secret", ""),
                image=request.FILES.get("image"), remove_image="remove_image" in data,
                countries=data.get("countries", "").replace(",", " ").split(),
                currencies=data.get("currencies", "").replace(",", " ").split(),
                display_order=_int(data.get("display_order")), actor=request.user, request=request,
            )  # fmt: skip
        except DomainError as exc:
            error = _error_key(exc)
        else:
            _say(request, messages.SUCCESS, "control.payments.saved")
            return redirect("control:payment_gateways")
    context = {
        "config": config,
        "error": error,
        "modes": ["SANDBOX", "LIVE"],
        "webhook_url": request.build_absolute_uri(reverse("billing-webhook", args=[config.provider])),
        "events": billing_selectors.recent_events(20),
    }
    return render(request, "control/pages/payments/gateways.html", context)


# --- Billing → Subscriptions, invoices, refunds


@staff_required("subscriptions.view_subscription")
def subscription_list(request):
    status, search = request.GET.get("status", ""), request.GET.get("q", "")
    page = Paginator(subscriptions.console_subscriptions(status=status, search=search), 50).get_page(
        request.GET.get("page")
    )
    context = {"subscriptions": page, "status": status, "search": search, "statuses": SubscriptionStatus.values}
    return render(request, "control/pages/payments/subscriptions.html", context)


@staff_required("subscriptions.change_subscription")
@require_POST
def subscription_sync(request):
    """Re-read from the provider: one subscription (`ref`) or all open ones."""
    ref, provider = request.POST.get("ref", ""), request.POST.get("provider", "")
    try:
        if ref:
            billing.sync_subscription(provider_name=provider, ref=ref)
            count = 1
        else:
            count = billing.reconcile()
    except Exception:  # noqa: BLE001 - provider down or misconfigured: say so, never 500 the console
        _say(request, messages.ERROR, "control.billing.error.service_unavailable")
    else:
        _say(request, messages.SUCCESS, "control.billing.synced", count=count)
    return redirect("control:billing_subscriptions")


@staff_required("billing.view_invoice")
def invoice_list(request):
    status, search = request.GET.get("status", ""), request.GET.get("q", "")
    page = Paginator(billing_selectors.console_invoices(search=search, status=status), 50).get_page(
        request.GET.get("page")
    )
    context = {
        "invoices": page,
        "status": status,
        "search": search,
        "statuses": InvoiceStatus.values,
        "pending": billing_selectors.pending_refunds(),
    }
    return render(request, "control/pages/payments/invoices.html", context)


@staff_required("billing.view_invoice")
def invoice_detail(request, public_id):
    invoice = billing_selectors.console_invoice(public_id)
    if invoice is None:
        raise Http404
    if request.method == "POST":
        if not request.user.has_perm("billing.add_refund"):
            raise Http404
        try:
            billing.request_refund(invoice=invoice, amount=request.POST.get("amount", "0"),
                                   reason=request.POST.get("reason", ""), actor=request.user,
                                   request=request)  # fmt: skip
        except (DomainError, ArithmeticError) as exc:
            _say(request, messages.ERROR,
                 _error_key(exc) if isinstance(exc, DomainError) else "control.billing.error.invalid")  # fmt: skip
        else:
            _say(request, messages.SUCCESS, "control.billing.refund_requested")
        return redirect("control:billing_invoice", public_id=invoice.public_id)
    return render(request, "control/pages/payments/invoice.html", {"invoice": invoice,
                                                                   "refunds": invoice.refunds.all()})  # fmt: skip


@staff_required("billing.approve_refund")
@require_POST
@reauth_required
def refund_decide(request, public_id):
    refund = billing_selectors.refund(public_id)
    if refund is None:
        raise Http404
    try:
        if request.POST.get("decision") == "approve":
            billing.approve_refund(refund=refund, actor=request.user, request=request)
        else:
            billing.reject_refund(refund=refund, actor=request.user, request=request)
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
    else:
        _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:billing_invoice", public_id=refund.invoice.public_id)
