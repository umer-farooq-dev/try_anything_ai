"""Partner demo showcase (P11-T04): a signed, expiring link opens the brand's page without a login."""

from django.shortcuts import render

from apps.catalog import selectors as catalog
from apps.partners import services as partners

from .catalog import _viewer

SHOWCASE = 24


def demo(request, token):
    partner = partners.demo_partner(token)
    if partner is None:
        return render(request, "storefront/pages/demo.html", {"expired": True}, status=410)
    languages, country = _viewer(request)
    brand = partner.brand
    catalog.localize(languages=languages, brands=[brand])
    rows = catalog.public_products(country).filter(brand=brand).order_by("-first_seen_at", "-id")
    tryon = list(rows.filter(tryon_mode__in=["LIVE_2D", "LIVE_3D", "VIEWER_360"])[:SHOWCASE])
    others = list(rows.exclude(pk__in=[p.pk for p in tryon])[:SHOWCASE])
    catalog.localize(languages=languages, products=tryon + others)
    context = {"brand": brand, "tryon": tryon, "others": others, "since": catalog.new_arrival_since()}
    return render(request, "storefront/pages/demo.html", context)
