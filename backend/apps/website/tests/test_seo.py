"""P4-T08: robots, sitemaps per language, manifest, page metadata."""

import pytest

from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.localization import services as l10n_services
from apps.localization.models import Language

pytestmark = pytest.mark.django_db


def test_P4_T08_robots_and_sitemaps_list_every_language(client, catalog):  # noqa: F811
    Language.objects.create(code="fr", name="French", native_name="Français")
    l10n_services.invalidate_cache()
    robots = client.get("/robots.txt").content.decode()
    assert "Disallow: /control/" in robots and "Sitemap: http://testserver/sitemap.xml" in robots
    index = client.get("/sitemap.xml").content.decode()
    assert "/sitemap-en.xml" in index and "/sitemap-fr.xml" in index
    french = client.get("/sitemap-fr.xml").content.decode()
    aviator = catalog["aviator"]
    assert f"http://testserver/fr/p/{aviator.slug}/" in french and "http://testserver/fr/brands/ray-ban/" in french
    english = client.get("/sitemap-en.xml").content.decode()
    assert f"http://testserver/p/{aviator.slug}/" in english and catalog["draft"].slug not in english
    assert client.get("/sitemap-xx.xml").status_code == 404


def test_P4_T08_manifest_and_meta(client, catalog):  # noqa: F811
    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["name"] == "TryAnything AI" and {i["sizes"] for i in manifest["icons"]} == {"192x192", "512x512"}
    pdp = client.get(f"/p/{catalog['aviator'].slug}/").content.decode()
    assert '<meta property="og:type" content="product">' in pdp and 'rel="manifest"' in pdp
    assert '<meta name="robots" content="noindex,follow">' in client.get("/search/?q=x").content.decode()


def test_P4_T12_language_prefixed_pdp_has_lang_and_every_hreflang(client, catalog):  # noqa: F811
    Language.objects.create(code="fr", name="French", native_name="Français")
    l10n_services.invalidate_cache()
    slug = catalog["aviator"].slug
    page = client.get(f"/fr/p/{slug}/").content.decode()
    assert '<html lang="fr"' in page
    for code in ("en", "fr", "x-default"):
        assert f'hreflang="{code}"' in page
    assert f'<link rel="canonical" href="http://testserver/fr/p/{slug}/">' in page


def test_P4_T13_choose_your_country_banner_until_a_country_is_known(client, catalog):  # noqa: F811
    from apps.localization.models import Country

    Country.objects.get_or_create(code="PK", defaults={"name": "Pakistan"})
    l10n_services.invalidate_cache()
    assert "data-country-banner" in client.get("/").content.decode()
    client.cookies["ta_country"] = "PK"
    assert "data-country-banner" not in client.get("/").content.decode()
