"""P3-T17 (ADR-028): duplicate candidates, staff merge / dismiss, merged slugs."""

import pytest
from django.core.cache import cache

from apps.catalog import services
from apps.catalog.models import DuplicateCandidate, Product, Variant
from apps.catalog.tests.test_public_api import API, catalog  # noqa: F401 - fixture
from apps.core.models import AuditEvent

pytestmark = pytest.mark.django_db


def _same_gtin(catalog):  # noqa: F811
    aviator, wayfarer = catalog["aviator"], catalog["wayfarer"]
    Variant.objects.filter(product__in=[aviator, wayfarer]).update(gtin="8053672000016")
    return aviator, wayfarer


def test_P3_T17_same_gtin_gives_one_open_candidate(catalog):  # noqa: F811
    aviator, wayfarer = _same_gtin(catalog)
    assert services.find_duplicates(product=wayfarer) == 1
    assert services.find_duplicates(product=aviator) == 0  # the pair exists already, whichever side looks
    assert services.find_all_duplicates() == 0
    candidate = DuplicateCandidate.objects.get()
    assert (candidate.primary_product, candidate.duplicate_product, candidate.reason, candidate.status) == (
        aviator, wayfarer, "SAME_GTIN", "OPEN",
    )  # fmt: skip


def test_P3_T17_merge_moves_everything_and_the_old_slug_points_to_the_kept_product(client, catalog):  # noqa: F811
    aviator, wayfarer = _same_gtin(catalog)
    services.find_duplicates(product=wayfarer)
    kept = services.merge_duplicate(candidate=DuplicateCandidate.objects.get(), actor=None)
    wayfarer.refresh_from_db()
    assert kept == aviator and (wayfarer.status, wayfarer.merged_into) == ("ARCHIVED", aviator)
    assert Variant.objects.filter(product=aviator).count() == 2 and not Variant.objects.filter(product=wayfarer)
    assert DuplicateCandidate.objects.get().status == "MERGED"
    assert AuditEvent.objects.filter(action="product.merged").exists()
    cache.clear()
    error = client.get(f"{API}/products/{wayfarer.slug}").json()["error"]
    assert (error["code"], error["details"]) == ("NOT_FOUND", {"merged_into": aviator.slug})
    assert services.find_duplicates(product=aviator) == 0  # merged products are never candidates again


def test_P3_T17_dismissed_pairs_stay_dismissed(catalog):  # noqa: F811
    aviator, wayfarer = _same_gtin(catalog)
    services.find_duplicates(product=wayfarer)
    services.dismiss_duplicate(candidate=DuplicateCandidate.objects.get(), actor=None)
    assert services.find_duplicates(product=wayfarer) == 0
    assert Product.objects.get(pk=wayfarer.pk).status == "PUBLISHED"
