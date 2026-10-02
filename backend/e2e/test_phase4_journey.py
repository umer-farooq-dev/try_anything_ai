"""Phase 4 E2E (docs/phases/phase-04.md): home → brand → category → new arrivals → PDP → colour → Buy → the
merchant (allowlisted domain) with one AffiliateClick; and the country switch hides what does not ship there.
Merchant images are served by a Playwright route and the merchant page is never loaded: nothing leaves the machine."""

import base64

import pytest
from django.apps import apps
from django.core.cache import cache

from apps.affiliate.models import AffiliateClick
from apps.catalog.models import Offer, ProductMedia, Variant
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.localization.models import Country

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("committed_db")]
PIXEL = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNkYAAAAAYAAjCB0C8AAAAASUVORK5CYII=")
VIEWPORTS = {"mobile": {"width": 390, "height": 844}, "desktop": {"width": 1366, "height": 900}}


def _serve_merchant(page):
    page.context.route("https://cdn.example/**", lambda route: route.fulfill(body=PIXEL, content_type="image/png"))


@pytest.mark.parametrize("screen", VIEWPORTS)
def test_P4_E2E_browse_to_buy(live_server, page, catalog, csp_violations, screen):  # noqa: F811
    aviator = catalog["aviator"]
    source = apps.get_model("ingestion", "MerchantSource").objects.get()
    source.allowed_domains = ["ray-ban.example"]
    source.save()
    red = Variant.objects.create(product=aviator, source=source, source_variant_id="av-red", color_family="RED",
                                 color_name="Red", size_label="M")  # fmt: skip
    ProductMedia.objects.create(product=aviator, variant=red, source_url="https://cdn.example/red.jpg",
                                sha256="r" * 64, width=1200, height=900, rights_status="APPROVED")  # fmt: skip
    page.set_viewport_size(VIEWPORTS[screen])
    _serve_merchant(page)

    page.goto(live_server.url + "/")
    page.locator("a.brand-tile", has_text="Ray-Ban").click()
    page.wait_for_url("**/brands/ray-ban/")
    page.locator("a[href='/brands/ray-ban/eyewear/sunglasses/']").first.click()
    page.wait_for_url("**/brands/ray-ban/eyewear/sunglasses/")
    page.goto(page.url + "?view=new")
    page.locator(".shop-card a", has_text="Aviator Classic").first.click()
    page.wait_for_url(f"**/p/{aviator.slug}/")

    main = page.locator("#pdp-main-image")
    before = main.get_attribute("src")
    page.locator(".pdp-swatch", has_text="Red").click()
    assert main.get_attribute("src") == "https://cdn.example/red.jpg" != before  # gallery follows the colour

    # Playwright does not route a followed redirect, so check where /r/ sends the viewer instead of loading it.
    with page.context.expect_event("response", lambda r: "/r/" in r.url) as redirect:
        page.locator("a[data-outbound]").click()
    assert redirect.value.status == 302
    assert (
        redirect.value.headers["location"]
        == Offer.objects.get(variant__product=aviator, variant__source_variant_id=aviator.title).product_url
    )
    assert AffiliateClick.objects.filter(destination_domain="shop.ray-ban.example").count() == 1
    assert csp_violations == []


def test_P4_E2E_country_switch_hides_products_that_do_not_ship(live_server, page, catalog):  # noqa: F811
    Country.objects.get_or_create(code="US", defaults={"name": "United States"})
    Country.objects.get_or_create(code="DE", defaults={"name": "Germany"})
    apps.get_model("ingestion", "MerchantSource").objects.update(ship_scope="WORLDWIDE")
    Offer.objects.filter(variant__product=catalog["aviator"]).update(ship_countries=["US"])  # only this one
    cache.clear()  # cached country lists
    _serve_merchant(page)

    page.goto(live_server.url + "/brands/ray-ban/")
    banner = page.locator("[data-country-banner]")
    banner.locator("select[name=country]").select_option("DE")
    with page.expect_navigation():
        banner.locator("button[type=submit]").click()
    assert page.locator("[data-country-banner]").count() == 0  # the choice is remembered
    assert "Aviator Classic" not in page.content() and "Wayfarer" in page.content()  # brand page still opens

    response = page.goto(live_server.url + f"/p/{catalog['aviator'].slug}/")
    assert response is not None and response.status == 404
    assert "Not available in your country" in page.content()
