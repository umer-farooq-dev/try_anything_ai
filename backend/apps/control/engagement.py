"""Control console (Phase 10): editorial looks, recommendation settings (weights + on/off) and the brand/product
funnel. Labels are translation keys; every number the ranker uses is edited here."""

import re
from datetime import timedelta

import waffle
from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from apps.analytics import selectors as analytics
from apps.catalog import selectors as catalog
from apps.catalog.enums import ColorFamily
from apps.core.exceptions import DomainError
from apps.engagement import selectors, services

from .access import staff_required
from .assets import _error_key, _say

FUNNEL_DAYS = (7, 30, 90)
_SLUG = re.compile(r"/p/([\w-]+)/?")


@staff_required("engagement.change_recommendationsettings")
def recommendations(request):
    row = services.settings_row()
    if request.method == "POST":
        data = {name: request.POST.get(name, "") for name in [*services.WEIGHTS, *services.INT_LIMITS]}
        data["neutral_colors"] = request.POST.getlist("neutral_colors")
        try:
            services.save_settings(data=data, enabled=request.POST.get("enabled") == "on", actor=request.user,
                                   request=request)  # fmt: skip
        except DomainError as exc:
            _say(request, messages.ERROR, _error_key(exc))
        else:
            _say(request, messages.SUCCESS, "control.catalog.saved")
        return redirect("control:recommendations")
    context = {"settings": row, "enabled": waffle.switch_is_active(services.SWITCH), "colors": ColorFamily.values,
               "weights": [(name, getattr(row, name)) for name in services.WEIGHTS],
               "limits": [(name, low, high, getattr(row, name))
                          for name, (low, high) in services.INT_LIMITS.items()]}  # fmt: skip
    return render(request, "control/pages/engagement/recommendations.html", context)


def _product_ids(raw: str) -> list[str]:
    """One product per line: its page link (…/p/<slug>/), slug or id → product ids (unknown lines are kept, so
    the service reports them)."""
    ids = []
    for line in raw.splitlines():
        line = line.strip()
        if not line:
            continue
        match = _SLUG.search(line)
        key = match.group(1) if match else line
        found = catalog.public_products().filter(slug=key).first() or catalog.public_products().filter(
            public_id=key).first()  # fmt: skip
        ids.append(found.public_id if found else key)
    return ids


@staff_required("engagement.view_savedlook")
def looks(request):
    if request.method == "POST":
        if not request.user.has_perm("engagement.add_savedlook"):
            raise Http404
        return _save(request, None)
    return render(request, "control/pages/engagement/looks.html", {"looks": selectors.editorial_looks()})


def _save(request, look):
    try:
        look = services.save_editorial_look(look=look, title=request.POST.get("title", ""),
                                            product_ids=_product_ids(request.POST.get("products", "")),
                                            actor=request.user, request=request)  # fmt: skip
    except DomainError as exc:
        _say(request, messages.ERROR, _error_key(exc))
        return redirect(
            "control:looks" if look is None else "control:look", *([] if look is None else [look.public_id])
        )
    _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:look", look.public_id)


@staff_required("engagement.view_savedlook")
def look(request, public_id):
    found = selectors.editorial_look(public_id)
    if found is None:
        raise Http404
    if request.method == "POST":
        if not request.user.has_perm("engagement.change_savedlook"):
            raise Http404
        return _save(request, found)
    items = list(found.items.select_related("product__brand"))
    products = "\n".join(item.product.slug for item in items)
    return render(request, "control/pages/engagement/look.html", {"look": found, "items": items, "products": products})


@staff_required("engagement.delete_savedlook")
@require_POST
def delete_look(request, public_id):
    found = selectors.editorial_look(public_id)
    if found is None:
        raise Http404
    services.delete_editorial_look(look=found, actor=request.user, request=request)
    _say(request, messages.SUCCESS, "control.catalog.saved")
    return redirect("control:looks")


@staff_required("analytics.view_dailyfunnel")
def funnel(request):
    days = int(request.GET["days"]) if request.GET.get("days", "").isdigit() else 30
    days = days if days in FUNNEL_DAYS else 30
    end = timezone.now().date()
    start = end - timedelta(days=days - 1)
    brand = catalog.brand(request.GET.get("brand", "")) if request.GET.get("brand") else None
    context = {
        "days": days,
        "day_options": FUNNEL_DAYS,
        "start": start,
        "end": end,
        "brand": brand,
        "rows": analytics.funnel_by_product(brand.pk, start, end) if brand else analytics.funnel_by_brand(start, end),
        "total": analytics.funnel_total(start, end),
    }
    return render(request, "control/pages/reports/funnel.html", context)
