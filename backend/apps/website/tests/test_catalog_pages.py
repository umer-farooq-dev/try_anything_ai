"""P4-T01/T02/T04: website catalog pages from the same selectors as the API (language + country aware)."""

import pytest
from django.core.cache import cache

from apps.catalog.models import Offer, Product
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.localization.models import Country

pytestmark = pytest.mark.django_db


def _page(client, url, status=200):
    response = client.get(url)
    assert response.status_code == status, url
    return response.content.decode()


def test_P4_T02_home_brands_brand_listing_and_search(client, catalog):  # noqa: F811
    home = _page(client, "/")
    assert "Wayfarer" in home and "Featured brands" in home and 'href="/brands/ray-ban/"' in home
    brands = _page(client, "/brands/?letter=O")
    assert "Oakley" in brands and "Ray-Ban" not in brands
    brand = _page(client, "/brands/ray-ban/")
    assert "/brands/ray-ban/eyewear/sunglasses/" in brand and "Aviator Classic" in brand
    listing = _page(client, "/brands/ray-ban/eyewear/sunglasses/?color=RED")
    assert "Wayfarer" in listing and "Aviator Classic" not in listing
    assert "Optical Frame RX" in _page(client, "/c/eyewear/")  # cross-brand, sub-categories included
    assert "Holbrook" in _page(client, "/search/?q=holbrook")
    assert "Hidden Draft" not in _page(client, "/search/?q=hidden")  # REVIEW products never show
    _page(client, "/brands/no-such-brand/", 404)


def test_P4_T04_product_page_and_its_country_and_merge_rules(client, catalog):  # noqa: F811
    aviator = catalog["aviator"]
    pdp = _page(client, f"/p/{aviator.slug}/")
    assert "Aviator Classic" in pdp and "Buy at Ray-Ban" in pdp and 'rel="sponsored noopener noreferrer"' in pdp
    assert 'referrerpolicy="no-referrer"' in pdp and "getUserMedia" not in pdp  # camera never on PDP load

    Country.objects.get_or_create(code="DE", defaults={"name": "Germany"})
    Offer.objects.filter(variant__product=aviator).update(ship_countries=["US"])
    cache.clear()
    assert "Not available in your country" in _page(client, f"/p/{aviator.slug}/?country=DE", 404)

    Product.objects.filter(pk=catalog["wayfarer"].pk).update(merged_into=aviator, status="ARCHIVED")
    response = client.get(f"/p/{catalog['wayfarer'].slug}/")
    assert (response.status_code, response["Location"]) == (301, f"/p/{aviator.slug}/")


def test_P4_T02_merchant_images_are_allowed_by_the_csp(client, catalog):  # noqa: F811
    assert "img-src 'self' data: blob: https:" in client.get("/").headers["Content-Security-Policy"]
