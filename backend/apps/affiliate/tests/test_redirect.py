"""P4-T05 / F8: signed Buy links, the /r/ redirect and its checks."""

from datetime import timedelta

import pytest
from django.core import signing
from django.core.cache import cache

from apps.affiliate import services
from apps.affiliate.models import AffiliateClick
from apps.catalog.models import Offer
from apps.catalog.tests.test_public_api import API, catalog  # noqa: F401 - fixture
from apps.localization.models import Country

pytestmark = pytest.mark.django_db


def _offer(catalog):  # noqa: F811
    offer = Offer.objects.get(variant__product=catalog["aviator"])
    offer.source.allowed_domains = ["ray-ban.example"]
    offer.source.save()
    return offer


def test_P4_T05_buy_link_redirects_to_an_allowed_shop_and_records_one_click(client, catalog):  # noqa: F811
    offer = _offer(catalog)
    url = client.get(f"{API}/products/{catalog['aviator'].slug}").json()["buy"]["redirect_url"]
    assert url.startswith("http://testserver/r/")
    path = url.removeprefix("http://testserver")
    response = client.get(path)
    assert (response.status_code, response["Location"]) == (302, offer.product_url)
    click = AffiliateClick.objects.get()
    assert (click.offer, click.destination_domain, click.page_context) == (offer, "shop.ray-ban.example", "PDP")
    client.get(path)  # the same viewer again: still redirected, still one click
    assert AffiliateClick.objects.count() == 1

    pdp = client.get(f"/p/{catalog['aviator'].slug}/").content.decode()
    assert 'href="http://testserver/r/' in pdp  # the website Buy button uses the signed link too


def test_P4_T05_tampered_or_expired_tokens_go_to_the_error_page(client, catalog, monkeypatch):  # noqa: F811
    offer = _offer(catalog)
    token = services.mint(offer)
    response = client.get(f"/r/{token[:-2]}xx")
    assert response["Location"] == "/redirect-error/" and not AffiliateClick.objects.exists()
    real_loads = signing.loads
    monkeypatch.setattr(signing, "loads", lambda *a, **k: real_loads(*a, **{**k, "max_age": timedelta(seconds=-1)}))
    assert client.get(f"/r/{token}")["Location"] == "/redirect-error/"
    assert client.get("/redirect-error/").status_code == 410


def test_P4_T05_destination_outside_the_allowed_domains_is_refused(client, catalog):  # noqa: F811
    offer = _offer(catalog)
    Offer.objects.filter(pk=offer.pk).update(product_url="https://evil.example/phish")
    assert client.get(f"/r/{services.mint(offer)}")["Location"] == "/redirect-error/"
    Offer.objects.filter(pk=offer.pk).update(product_url="http://shop.ray-ban.example/plain-http")
    assert client.get(f"/r/{services.mint(offer)}")["Location"] == "/redirect-error/"
    assert not AffiliateClick.objects.exists()


def test_P4_T05_offer_not_shipping_to_the_viewer_is_refused(client, catalog):  # noqa: F811
    offer = _offer(catalog)
    Country.objects.get_or_create(code="DE", defaults={"name": "Germany"})
    Offer.objects.filter(pk=offer.pk).update(ship_countries=["US"])
    cache.clear()
    assert client.get(f"/r/{services.mint(offer)}?country=DE")["Location"] == "/redirect-error/"
