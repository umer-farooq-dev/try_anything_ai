from datetime import timedelta

import pytest
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from apps.catalog import quality
from apps.catalog import services as catalog_services
from apps.catalog.models import Offer, Product, SiteSetting
from apps.ingestion import services
from apps.ingestion.adapters import FeedResult
from apps.ingestion.adapters import base as adapter_base
from apps.ingestion.models import CatalogAlert
from apps.ingestion.tests.test_runs import FEED, _feed, _item

pytestmark = pytest.mark.django_db


@pytest.fixture
def feed(monkeypatch):
    served = {"body": FEED}
    monkeypatch.setattr(adapter_base, "download", lambda source: (served["body"], 200, {}))
    return served


def test_P3_T08_quality_decides_publish_or_review(source, feed):
    services.run_source(source=source)
    product = Product.objects.get()
    # identity 25 + in stock 20 + taxonomy 15 + colour 5 + URL 10 (image sizes unknown until P3-T09)
    assert (product.status, product.quality_score, product.unpublished_reasons) == ("PUBLISHED", 75, [])
    assert product.published_at is not None

    SiteSetting.objects.filter(pk=1).update(publish_min_quality=90)
    feed["body"] = _feed(_item("RB4000", group="RB4000", title="Clubmaster"))
    services.run_source(source=source)
    low = Product.objects.get(title="Clubmaster")
    assert (low.status, low.unpublished_reasons) == ("REVIEW", ["LOW_QUALITY"])  # below threshold → staff review


def test_P3_T08_stale_offers_hide_the_product_and_fresh_ones_bring_it_back(source, feed):
    services.run_source(source=source)
    product = Product.objects.get()
    Offer.objects.update(checked_at=timezone.now() - timedelta(hours=49))  # stale_after_hours = 48
    assert catalog_services.mark_stale_offers() == {"offers": 2, "hidden": 1, "archived": 0}
    product.refresh_from_db()
    assert product.status == "STALE" and "NO_PRICE" in product.unpublished_reasons

    services.run_source(source=source)  # the source lists the same items again
    product.refresh_from_db()
    assert product.status == "PUBLISHED" and not Offer.objects.filter(is_stale=True).exists()

    Offer.objects.update(checked_at=timezone.now() - timedelta(hours=49))
    catalog_services.mark_stale_offers()
    Product.objects.update(updated_at=timezone.now() - timedelta(days=15))
    assert catalog_services.mark_stale_offers()["archived"] == 1
    product.refresh_from_db()
    assert product.status == "ARCHIVED"


def test_P3_T08_a_quarter_of_requests_refused_pauses_the_source(source, monkeypatch):
    blocked = FeedResult(http_stats={"2xx": 3, "429": 1})  # 25 % refused
    monkeypatch.setattr(services, "fetch", lambda source, kind: blocked)
    run = services.run_source(source=source)
    source.refresh_from_db()
    assert run is not None and source.status == "PAUSED" and source.paused_reason.startswith("auto: 25%")
    alert = CatalogAlert.objects.get()
    assert (alert.kind, alert.run) == ("SOURCE_PAUSED", run)
    assert not PeriodicTask.objects.filter(name__contains=source.public_id, enabled=True).exists()


def test_P3_T08_three_failed_runs_in_a_row_pause_the_source(source, monkeypatch):
    def refuse(_source):
        raise adapter_base.AdapterError("auth_failed")

    monkeypatch.setattr(adapter_base, "download", refuse)
    for _ in range(3):
        services.run_source(source=source)
    source.refresh_from_db()
    assert (source.status, source.consecutive_failures) == ("PAUSED", 3)
    assert services.run_source(source=source) is None  # paused sources do not run


def test_P3_T08_without_permission_a_product_is_not_publishable(source, feed):
    services.run_source(source=source)
    points, reasons = quality.score(Product.objects.get(), threshold=70, policy_ok=False)
    assert (points, reasons) == (75, ["NO_PERMISSION"])


def test_P3_T08_large_images_add_media_points_and_the_stale_check_is_scheduled(source, feed):
    from apps.catalog.models import ProductMedia

    services.run_source(source=source)
    product = Product.objects.get()
    ProductMedia.objects.filter(product=product).update(width=1200, height=900)
    assert quality.score(product, threshold=70)[0] == 95
    assert PeriodicTask.objects.filter(name="catalog.mark_stale_offers", enabled=True).exists()
