"""Website catalog pages (docs/08 §3, P4-T01/T02/T04): server-rendered from the catalog selectors, in the viewer's
language and country (ADR-026/027) — the same rules as the public API."""

from datetime import timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

import waffle
from django.conf import settings
from django.contrib.auth.views import redirect_to_login
from django.core.paginator import Paginator
from django.http import Http404
from django.shortcuts import redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.utils import timezone
from rest_framework.request import Request
from rest_framework.views import APIView

from apps.affiliate import services as affiliate
from apps.analytics import selectors as analytics
from apps.assets import selectors as assets
from apps.catalog import selectors as catalog
from apps.catalog.api.serializers import ProductFiltersIn, media_url
from apps.catalog.enums import BrandTier, ColorFamily, Gender
from apps.core.api.pagination import CursorPagination
from apps.core.subjects import get_subject
from apps.localization import selectors as l10n
from apps.tryon import selectors as tryon_selectors
from apps.tryon import services as tryon_services
from apps.tryon import vton
from apps.tryon.enums import AlignmentReason

from . import engagement

PAGE_SIZE = 24


def _viewer(request) -> tuple[list[str], str | None]:
    locale = request.locale
    languages = list(dict.fromkeys([locale.language.code, l10n.defaults()[0]]))
    return languages, (locale.country.code if locale.country else None)


def _filters(request, **fixed) -> dict:
    """URL query → validated `/products` filters (bad values are dropped, never an error page)."""
    form = ProductFiltersIn(data=request.GET)
    data = form.validated_data if form.is_valid() else {}
    data.setdefault("currency", request.locale.currency.code)
    return {**data, **fixed}


def _cards(request, rows, filters: dict, *, since=None) -> tuple[list, str | None]:
    """One cursor page of product cards (docs/05 §1.4, the same cursor as the API) → (products, next cursor)."""
    languages, country = _viewer(request)
    rows, ordering = catalog.filter_products(rows, filters=filters, since=since, country=country)
    pager, view = CursorPagination(), APIView()
    view.cursor_ordering = ordering  # type: ignore[attr-defined]  # read by CursorPagination.get_ordering
    products = pager.paginate_queryset(rows.order_by(*ordering), Request(request), view=view) or []
    catalog.localize(languages=languages, products=products)
    next_link = pager.get_next_link()
    return products, (parse_qs(urlsplit(next_link).query).get("cursor", [None])[0] if next_link else None)


def _listing(request, template: str, rows, context: dict, **fixed):
    filters = _filters(request, **fixed)
    query = request.GET.copy()
    query.pop("cursor", None)
    products, next_cursor = _cards(request, rows, filters)
    context |= {
        "products": products,
        "next_cursor": next_cursor,
        "filters": filters,
        "query": query.urlencode(),
        "colors": ColorFamily.values,
        "genders": Gender.values,
        "sorts": ("newest", "price_asc", "price_desc"),
        "since": catalog.new_arrival_since(),
    }
    if request.headers.get("X-Fragment") == "listing":  # "Load more": only the next cards and link
        template = "storefront/partials/listing_page.html"
    return render(request, template, context)


def home(request):
    languages, country = _viewer(request)
    since = catalog.new_arrival_since()

    def scores(ids):  # ADR-041: a brand's best products = most viewed and saved in the last 30 days
        return analytics.popularity(ids, since=timezone.now() - timedelta(days=30))

    context = catalog.home_page(languages, country, scores=scores) | {
        "since": since, "recommended": engagement.rail(request, context="home")}  # fmt: skip
    return render(request, "storefront/pages/home.html", context)


def brands(request):
    languages, _ = _viewer(request)
    letter = request.GET.get("letter", "")[:1]
    tier = request.GET.get("tier", "") if request.GET.get("tier") in BrandTier.values else ""
    rows = catalog.public_brands(
        search=request.GET.get("q", "")[:120], tier=tier, letter=letter if letter.isalpha() else ""
    )
    page = Paginator(rows.order_by("name"), 60).get_page(request.GET.get("page"))
    catalog.localize(languages=languages, brands=page.object_list)
    context = {"page": page, "letters": "ABCDEFGHIJKLMNOPQRSTUVWXYZ", "letter": letter, "tiers": BrandTier.values,
               "tier": tier, "q": request.GET.get("q", "")}  # fmt: skip
    return render(request, "storefront/pages/brands.html", context)


def brand(request, brand_slug):
    """Brand page: always shown for an ACTIVE brand (ADR-027), category chips with counts, new arrivals first."""
    found = catalog.public_brand(brand_slug)
    if found is None:
        raise Http404
    languages, country = _viewer(request)
    catalog.localize(languages=languages, brands=[found])
    since = catalog.new_arrival_since()
    arrivals = list(catalog.public_products(country).filter(brand=found, first_seen_at__gte=since)
                    .order_by("-first_seen_at", "-id")[:12])  # fmt: skip
    catalog.localize(languages=languages, products=arrivals)
    context = {"brand": found, "categories": catalog.brand_categories(found, languages, country),
               "arrivals": arrivals, "since": since}  # fmt: skip
    return render(request, "storefront/pages/brand.html", context)


def brand_category(request, brand_slug, category_path):
    found = catalog.public_brand(brand_slug)
    category = catalog.category_by_path(category_path.strip("/"))
    if found is None or category is None or not category.is_active:
        raise Http404
    languages, country = _viewer(request)
    catalog.localize(languages=languages, brands=[found], categories=[category])
    new_only = request.GET.get("view") == "new"
    return _listing(
        request, "storefront/pages/listing.html", catalog.public_products(country).filter(brand=found),
        {"brand": found, "category": category, "new_only": new_only},
        category=category.path, **({"new_arrivals": True} if new_only else {}),
    )  # fmt: skip


def category(request, category_path):
    found = catalog.category_by_path(category_path.strip("/"))
    if found is None or not found.is_active:
        raise Http404
    languages, country = _viewer(request)
    catalog.localize(languages=languages, categories=[found])
    return _listing(request, "storefront/pages/listing.html", catalog.public_products(country),
                    {"category": found}, category=found.path)  # fmt: skip


def search(request):
    _, country = _viewer(request)
    return _listing(request, "storefront/pages/listing.html", catalog.public_products(country),
                    {"search": request.GET.get("q", "")})  # fmt: skip


def redirect_error(request):
    """F8: an expired, tampered or no-longer-valid Buy link lands here, never on the merchant."""
    return render(request, "storefront/pages/redirect_error.html", status=410)


def _viewer_url(product) -> str:
    """P6-T12: the published 3D model (high detail) for the inline 360° viewer; '' when none is live."""
    asset = assets.asset_for_product(product)
    version = asset.active_version if asset else None
    return assets.public_url(version.public_high_key) if version else ""


PDP_MORE = 4  # "More from this brand" row on the product page


def product(request, slug):
    """PDP. Unavailable in the viewer's country → the not-available page with 404 (ADR-027); merged → 301."""
    languages, country = _viewer(request)
    found = catalog.public_product(slug, country)
    if found is None:
        target = catalog.merged_target(slug)
        if target is not None:
            return redirect("website:product", slug=target.slug, permanent=True)
        return render(request, "storefront/pages/not_available.html", {"slug": slug}, status=404)
    catalog.localize(languages=languages, products=[found])
    media = [{"id": m.public_id, "url": media_url(m), "variant": m.variant_id, "alt": found.title}
             for m in found.media.all()]  # fmt: skip
    variants = list(found.variants.all())
    offers = [offer for variant in variants for offer in variant.offers.all()]
    best = min(offers, key=lambda offer: (not offer.in_stock, offer.amount)) if offers else None
    more = list(catalog.public_products(country).filter(brand=found.brand).exclude(pk=found.pk)
                .order_by("-first_seen_at", "-id")[:PDP_MORE])  # fmt: skip
    catalog.localize(languages=languages, products=more)
    swatches: dict[str, object] = {}
    for variant in variants:
        swatches.setdefault(variant.color_family, variant)
    context = {
        "product": found,
        "buy_url": affiliate.redirect_url(request, best) if best else None,
        "media": media,
        "variants": variants,
        "swatches": list(swatches.values()),
        "sizes": sorted({variant.size_label for variant in variants if variant.size_label}),
        "best": best,
        "checked_at": max((offer.checked_at for offer in offers), default=None),
        "viewer": _viewer_url(found),
        "live_tryon": (found.tryon_mode in ("LIVE_2D", "LIVE_3D") and assets.live_enabled(found.category.kind))
        or tryon_selectors.garment3d_config(found) is not None,
        "since": catalog.new_arrival_since(),
        "photo_tryon": photo_available(found, request),
        "more_from_brand": more,
    } | engagement.pdp_context(request, found)
    return render(request, "storefront/pages/product.html", context)


TRY_MORE = 12  # same-category carousel length on the live mirror


def try_on(request, slug):
    """P7-T06 live mirror page (docs/08 §4): LIVE_3D products only; everything else goes back to the PDP."""
    languages, country = _viewer(request)
    found = catalog.public_product(slug, country)
    if found is None:
        return redirect("website:product", slug=slug)
    garment = tryon_selectors.garment3d_config(found)
    if garment is not None:
        return _try_garment(request, found, garment, languages)
    if found.tryon_mode not in ("LIVE_2D", "LIVE_3D") or not assets.live_enabled(found.category.kind):
        return redirect("website:product", slug=found.slug)
    catalog.localize(languages=languages, products=[found])
    swatches: dict[str, object] = {}
    for variant in found.variants.all():
        swatches.setdefault(variant.color_family, variant)
    more = list(catalog.public_products(country).filter(category=found.category, tryon_mode__in=["LIVE_2D", "LIVE_3D"])
                .exclude(pk=found.pk).select_related("brand")[:TRY_MORE])  # fmt: skip
    catalog.localize(languages=languages, products=more)
    page = {
        "product": found.public_id,
        "brand": found.brand.public_id,
        "slug": found.slug,
        "variant": request.GET.get("variant", ""),
        "pdp_url": reverse("website:product", kwargs={"slug": found.slug}),
        "static": {
            "worker": static("storefront/js/tryon/vision.worker.js"),
            "bundle": settings.STATIC_URL + "vendor/mediapipe/vision_bundle.mjs",
            "wasm": settings.STATIC_URL + "vendor/mediapipe/wasm",
            "viewer": static("vendor/model-viewer/model-viewer.min.js"),
        },
    }
    context = {
        "product": found,
        "swatches": list(swatches.values()),
        "more": more,
        "page": page,
        "media": [media_url(m) for m in found.media.all()[:1]],
        "report_reasons": AlignmentReason.values,
    }
    return render(request, "storefront/pages/try.html", context)


def _try_garment(request, found, garment: dict, languages):
    """ADR-038 live 3D garment page: rigged template + this product's published textures, all on the device."""
    catalog.localize(languages=languages, products=[found])
    colours: list[dict] = []
    for variant in found.variants.all():
        url = garment["textures"].get(variant.public_id) or garment["textures"].get("")
        if url and all(c["texture"] != url for c in colours):
            colours.append({"variant": variant.public_id, "texture": url, "color": variant.color_family,
                            "name": variant.color_name})  # fmt: skip
    if not colours:
        colours.append({"variant": "", "texture": next(iter(garment["textures"].values())), "color": "", "name": ""})
    page = {
        "product": found.public_id,
        "brand": found.brand.public_id,
        "template": garment["template_url"],
        "calibration": garment["calibration"],
        "colours": colours,
        "static": {
            "worker": static("storefront/js/tryon/vision.worker.js"),
            "bundle": settings.STATIC_URL + "vendor/mediapipe/vision_bundle.mjs",
            "wasm": settings.STATIC_URL + "vendor/mediapipe/wasm",
            "model": settings.STATIC_URL + "vendor/mediapipe/models/pose_landmarker_lite.task",
        },
    }
    context = {"product": found, "page": page, "colours": colours,
               "media": [media_url(m) for m in found.media.all()[:1]]}  # fmt: skip
    return render(request, "storefront/pages/garment.html", context)


def photo_available(product, request=None) -> bool:
    """P8: the photo try-on call to action shows only while `vton_enabled` is on (or, for staff, while the ADR-040
    test mode is on), for clothing."""
    if product.category.garment_type == "NONE":
        return False
    return waffle.switch_is_active(vton.SWITCH) or (request is not None and vton.enabled_for(get_subject(request)))


def photo_try_on(request, slug):
    """P8-T09/T10 dress photo try-on page; anything else (or the feature off) goes back to the product page."""
    languages, country = _viewer(request)
    found = catalog.public_product(slug, country)
    if found is None:
        return redirect("website:product", slug=slug)
    if not photo_available(found, request):
        return redirect("website:product", slug=found.slug)
    catalog.localize(languages=languages, products=[found])
    swatches: dict[str, Any] = {}
    for variant in found.variants.all():
        swatches.setdefault(variant.color_family, variant)
    row = vton.settings_row()
    first = next(iter(swatches.values()), None)
    upper = found.category.garment_type == "TOP"  # a shirt needs head to hips only, not the whole body
    page = {
        "product": found.public_id,
        "brand": found.brand.public_id,
        "variant": request.GET.get("variant") or (first.public_id if first else ""),
        "rules": {"framing": "UPPER" if upper else "FULL",
                  "upper_min_height": float(row.guide_upper_min_height),
                  "upper_max_height": float(row.guide_upper_max_height),
                  "min_height": float(row.guide_min_height), "max_height": float(row.guide_max_height),
                  "level": float(row.guide_level), "arms": float(row.guide_arms),
                  "visibility": float(row.guide_visibility), "hold_seconds": float(row.guide_hold_seconds)},
        "countdown": row.countdown_seconds,
        "capture": {"max_px": row.capture_max_px, "quality": float(row.capture_quality)},
        "static": {
            "worker": static("storefront/js/tryon/vision.worker.js"),
            "bundle": settings.STATIC_URL + "vendor/mediapipe/vision_bundle.mjs",
            "wasm": settings.STATIC_URL + "vendor/mediapipe/wasm",
            "model": static("vendor/mediapipe/models/pose_landmarker_lite.task"),
        },
    }  # fmt: skip
    context = {
        "product": found,
        "swatches": list(swatches.values()),
        "page": page,
        "media": [media_url(m) for m in found.media.all()[:1]],
        "upload_hours": row.upload_ttl_hours,
        "reuse_days": row.reuse_ttl_days,
        "result_days": row.result_ttl_days,
        # ADR-040: staff test pictures call no AI service; otherwise name who receives the photo, if anyone.
        "test_mode": vton.test_mode_for(get_subject(request), row),
        "external": vton.EXTERNAL.get(row.provider, ""),
        "upper_body": upper,
    }
    return render(request, "storefront/pages/photo.html", context)


def live_dress(request, slug):
    """P13-T01 live dress try-on prototype (ADR-032): staff only until the founder's go; clothing products whose
    variants have a clean picture. Everything runs on the device."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    if not request.user.is_staff:
        raise Http404
    languages, country = _viewer(request)
    found = catalog.public_product(slug, country)
    if found is None or found.category.garment_type == "NONE":
        raise Http404
    catalog.localize(languages=languages, products=[found])
    swatches: list[dict[str, Any]] = []
    for variant in found.variants.all():
        picture = catalog.garment_media(found, variant)
        if picture and all(s["color"] != variant.color_family for s in swatches):
            swatches.append({"color": variant.color_family, "name": variant.color_name, "image": media_url(picture)})
    live = tryon_services.settings_row()
    fit = live.garment_fit
    page = {
        "fit": fit,
        "smoothing": {"minCutoff": float(live.smoothing_min_cutoff), "beta": float(live.smoothing_beta)},
        "layer_max_px": fit["layer_max_px"],
        "static": {
            "worker": static("storefront/js/tryon/vision.worker.js"),
            "bundle": settings.STATIC_URL + "vendor/mediapipe/vision_bundle.mjs",
            "wasm": settings.STATIC_URL + "vendor/mediapipe/wasm",
            "model": static("vendor/mediapipe/models/pose_landmarker_lite.task"),
        },
    }
    ranges = {"width": (0.8, 2, 0.01), "length": (0.5, 2, 0.01), "neck": (0, 0.6, 0.01), "opacity": (0.3, 1, 0.01),
              "tolerance": (5, 120, 1)}  # fmt: skip
    sliders = [(name, *bounds, fit[name]) for name, bounds in ranges.items()]
    return render(request, "storefront/pages/dress.html", {"product": found, "swatches": swatches, "page": page,
                                                           "sliders": sliders})  # fmt: skip
