"""P3-T14: catalog translations (ADR-026) — served by language, searchable, edited in the console."""

import pytest
from django.core.cache import cache

from apps.catalog.tests.test_public_api import API, catalog  # noqa: F401 - fixture
from apps.localization import services as l10n_services
from apps.localization.models import Language

pytestmark = pytest.mark.django_db


@pytest.fixture
def french():
    language = Language.objects.create(code="fr", name="French", native_name="Français")
    l10n_services.invalidate_cache()
    return language


def _translate(product, french, *, publish, title="Aviateur Classique"):
    return l10n_services.save_manual_translation(
        owner_type="product", owner=product, language=french, publish=publish,
        values={"title": title, "description": "Monture en métal"},
    )  # fmt: skip


def test_P3_T14_published_french_title_is_served_and_a_draft_is_not(client, catalog, french):  # noqa: F811
    aviator = catalog["aviator"]
    _translate(aviator, french, publish=False)
    cache.clear()
    assert client.get(f"{API}/products/{aviator.slug}?lang=fr").json()["title"] == "Aviator Classic"  # draft only

    _translate(aviator, french, publish=True)
    cache.clear()
    body = client.get(f"{API}/products/{aviator.slug}?lang=fr").json()
    assert (body["title"], body["description"]) == ("Aviateur Classique", "Monture en métal")
    assert client.get(f"{API}/products/{aviator.slug}?lang=en").json()["title"] == "Aviator Classic"
    listed = client.get(f"{API}/products?lang=fr&brand=ray-ban&sort=price_desc").json()["results"]
    assert listed[0]["title"] == "Aviateur Classique"


def test_P3_T14_a_french_query_finds_the_published_french_title(client, catalog, french):  # noqa: F811
    assert client.get(f"{API}/products?q=pilote").json()["results"] == []
    _translate(catalog["aviator"], french, publish=True, title="Lunettes Pilote")
    titles = [row["title"] for row in client.get(f"{API}/products?q=pilote&lang=fr").json()["results"]]
    assert titles == ["Lunettes Pilote"]


def test_P3_T14_brand_and_category_names_follow_the_language(client, catalog, french):  # noqa: F811
    l10n_services.save_manual_translation(owner_type="category", owner=catalog["sunglasses"], language=french,
                                          publish=True, values={"name": "Lunettes de soleil"})  # fmt: skip
    cache.clear()
    tree = client.get(f"{API}/categories?lang=fr").json()
    assert [child["name"] for child in tree[0]["children"]] == ["Frames", "Lunettes de soleil"]
    brand = client.get(f"{API}/brands/ray-ban?lang=fr").json()
    assert "Lunettes de soleil" in [row["name"] for row in brand["categories"]]
