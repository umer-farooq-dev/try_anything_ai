"""Website favorites, looks, style profile and recommendation rails (P10-T06). Saving happens in the browser through
the API (engagement.js); these views only render, and the style profile form posts to the engagement service."""

import logging

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.views.decorators.http import require_POST

from apps.catalog import selectors as catalog
from apps.catalog.enums import ColorFamily
from apps.core.exceptions import DomainError
from apps.core.subjects import get_subject
from apps.engagement import selectors, services
from apps.engagement.enums import SIZE_KEYS, Occasion
from apps.localization import selectors as l10n

from .account import _say

log = logging.getLogger(__name__)


def _viewer(request) -> tuple[list[str], str | None]:
    locale = request.locale
    return list(dict.fromkeys([locale.language.code, l10n.defaults()[0]])), (
        locale.country.code if locale.country else None
    )


def rail(request, *, context: str, product=None) -> list[dict]:
    """Recommendations for a page; a failure never breaks the page (docs/10 §degradation)."""
    languages, country = _viewer(request)
    try:
        rows = selectors.recommendations(subject=get_subject(request), context=context, product=product,
                                         country=country, language=request.locale.language.code)  # fmt: skip
    except Exception:  # noqa: BLE001 - the page renders without the rail
        log.exception("recommendations.failed")
        return []
    catalog.localize(languages=languages, products=[row["product"] for row in rows])
    return rows


def pdp_context(request, product) -> dict:
    """Save / add-to-look state for the product page, plus its "You may also like" rail."""
    subject = get_subject(request)
    looks = list(selectors.looks(subject)) if subject else []
    return {
        "is_favorite": product.pk in selectors.favorite_ids(subject),
        "looks": looks,
        "recommended": rail(request, context="pdp", product=product),
    }


def saved(request):
    """Favorites and looks of the visitor (user or guest)."""
    languages, country = _viewer(request)
    subject = get_subject(request)
    favorites = selectors.favorite_products(subject, country) if subject else []
    looks = [(look, selectors.look_products(look, country)) for look in selectors.looks(subject)] if subject else []
    catalog.localize(languages=languages, products=favorites + [p for _, rows in looks for _, p in rows])
    context = {"favorites": favorites, "looks": looks, "since": catalog.new_arrival_since()}
    return render(request, "storefront/pages/saved.html", context)


@login_required
def style_profile(request):
    profile = services.style_profile(request.user.pk)
    if request.method == "POST":
        data = {
            "sizes": {key: request.POST.get(f"size_{key}", "") for key in SIZE_KEYS},
            "budget_min": request.POST.get("budget_min", ""),
            "budget_max": request.POST.get("budget_max", ""),
            "currency": request.POST.get("currency", ""),
            "colors": request.POST.getlist("colors"),
            "occasions": request.POST.getlist("occasions"),
            "disliked_tags": [tag for tag in request.POST.get("disliked_tags", "").split(",")],
            "personalization_enabled": request.POST.get("personalization_enabled") == "on",
        }
        try:
            services.save_style_profile(user_id=request.user.pk, data=data, currencies=list(l10n.currencies()))
        except DomainError:
            _say(request, messages.ERROR, "site.style.invalid")
        else:
            _say(request, messages.SUCCESS, "site.style.saved")
        return redirect("website:account_style")
    context = {"active": "style", "profile": profile, "colors": ColorFamily.values, "occasions": Occasion.values,
               "size_keys": SIZE_KEYS, "currencies": sorted(l10n.currencies()),
               "default_currency": profile.currency or request.locale.currency.code}  # fmt: skip
    return render(request, "storefront/account/style.html", context)


@login_required
@require_POST
def reset_style_profile(request):
    services.reset_style_profile(user_id=request.user.pk)
    _say(request, messages.SUCCESS, "site.style.reset_done")
    return redirect("website:account_style")
