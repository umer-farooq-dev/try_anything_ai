"""P4-T08 / ADR-026: robots.txt, sitemaps (one per enabled language), PWA manifest."""

from django.http import HttpResponse, JsonResponse
from django.shortcuts import render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import translation
from django.views.decorators.cache import cache_page

from apps.catalog import selectors as catalog
from apps.localization import selectors as l10n

DISALLOW = ("/control/", "/accounts/", "/account/", "/api/", "/r/", "/search/")


@cache_page(3600)
def robots_txt(request):
    lines = ["User-agent: *", *(f"Disallow: {path}" for path in DISALLOW)]
    lines.append(f"Sitemap: {request.build_absolute_uri(reverse('sitemap-index'))}")
    return HttpResponse("\n".join(lines) + "\n", content_type="text/plain")


@cache_page(3600)
def sitemap_index(request):
    maps = [request.build_absolute_uri(reverse("sitemap", args=[code])) for code in l10n.languages()]
    return render(request, "storefront/seo/sitemap_index.xml", {"maps": maps}, content_type="application/xml")


@cache_page(3600)
def sitemap(request, language):
    if language not in l10n.languages():
        return HttpResponse(status=404)
    entries = catalog.sitemap_entries()
    with translation.override(language):  # the website URL prefix follows the active language
        urls = [(reverse("website:home"), None), (reverse("website:brands"), None)]
        urls += [(reverse("website:brand", args=[slug]), when) for slug, when in entries["brands"]]
        urls += [(reverse("website:category", args=[path]), when) for path, when in entries["categories"]]
        urls += [(reverse("website:product", args=[slug]), when) for slug, when in entries["products"]]
    rows = [{"loc": request.build_absolute_uri(url), "lastmod": when} for url, when in urls]
    return render(request, "storefront/seo/sitemap.xml", {"rows": rows}, content_type="application/xml")


def manifest(request):
    language = request.COOKIES.get("ta_lang") or l10n.defaults()[0]
    icons = [
        {"src": static(f"storefront/images/icon-{size}.png"), "sizes": f"{size}x{size}", "type": "image/png",
         "purpose": "any maskable"}
        for size in (192, 512)
    ]  # fmt: skip
    return JsonResponse(
        {
            "name": l10n.t("site.name", language=language),
            "short_name": l10n.t("site.name", language=language),
            "description": l10n.t("site.tagline", language=language),
            "start_url": "/",
            "scope": "/",
            "display": "standalone",
            "background_color": "#ffffff",
            "theme_color": "#111111",
            "icons": icons,
        },
        content_type="application/manifest+json",
    )
