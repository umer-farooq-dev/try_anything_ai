"""P3-T15 (ADR-027): a product is shown only where one of its fresh offers ships; brands stay visible."""

import pytest
from django.core.cache import cache

from apps.catalog.models import Offer
from apps.catalog.tests.test_public_api import API, catalog  # noqa: F401 - fixture
from apps.localization.models import Country

pytestmark = pytest.mark.django_db


@pytest.fixture
def shipping(catalog):  # noqa: F811
    for code in ("DE", "US"):
        Country.objects.get_or_create(code=code, defaults={"name": code})
    Offer.objects.update(ship_countries=["DE", "US"])  # every offer ships to both …
    Offer.objects.filter(variant__product=catalog["aviator"]).update(ship_countries=["US"])  # … except this one
    cache.clear()
    return catalog


def _titles(client, url):
    return {row["title"] for row in client.get(url).json()["results"]}


def test_P3_T15_unavailable_product_is_hidden_everywhere_but_its_brand_is_not(client, shipping):
    aviator = shipping["aviator"]
    assert "Aviator Classic" not in _titles(client, f"{API}/products?country=DE")
    assert "Aviator Classic" in _titles(client, f"{API}/products?country=US")
    assert _titles(client, f"{API}/products?country=DE&q=aviator") == set()
    suggest = client.get(f"{API}/search/suggest?q=Avi&country=DE").json()
    assert suggest["products"] == []
    assert client.get(f"{API}/products/{aviator.slug}?country=DE").status_code == 404
    assert client.get(f"{API}/products/{aviator.slug}?country=US").status_code == 200
    assert "ray-ban" in [row["slug"] for row in client.get(f"{API}/brands?country=DE").json()["results"]]
    brand = client.get(f"{API}/brands/ray-ban?country=DE").json()
    assert dict((row["path"], row["count"]) for row in brand["categories"])["eyewear/sunglasses"] == 1  # per country


def test_P3_T15_unknown_viewer_country_filters_nothing(client, shipping):
    assert "Aviator Classic" in _titles(client, f"{API}/products")


def test_P3_T15_offer_override_beats_the_source_rule(client, shipping):
    source = Offer.objects.filter(variant__product=shipping["aviator"]).get().source
    source.ship_scope, source.ship_countries = "LISTED", ["US"]
    source.save()
    Offer.objects.filter(variant__product=shipping["aviator"]).update(ship_countries=["DE"])
    assert "Aviator Classic" in _titles(client, f"{API}/products?country=DE")
    assert "Aviator Classic" not in _titles(client, f"{API}/products?country=US")
    Offer.objects.update(ship_countries=None)  # no feed list: the source's LISTED [US] rule decides
    assert _titles(client, f"{API}/products?country=DE") == set()
    assert len(_titles(client, f"{API}/products?country=US")) == 4
