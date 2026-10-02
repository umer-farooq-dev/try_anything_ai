"""P3-T18 (ADR-028): catalog alerts — price spike (held offer), catalog drop, stale source; acknowledge."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.utils import timezone

from apps.catalog.models import Offer
from apps.ingestion import services
from apps.ingestion.models import CatalogAlert, MerchantSource
from apps.ingestion.tests.test_runs import _feed, _item

pytestmark = pytest.mark.django_db
GOOD = _feed(_item("RB3025-001"), _item("RB3025-002", color="Black"))


def test_P3_T18_a_price_spike_holds_the_offer_until_acknowledged(source, feed):
    feed["body"] = GOOD
    services.run_source(source=source)
    feed["body"] = _feed(_item("RB3025-001", price="500.00 EUR"), _item("RB3025-002", color="Black"))
    services.run_source(source=source)  # 153 → 500 EUR: +227 %, limit 50 %
    alert = CatalogAlert.objects.get(kind="PRICE_SPIKE")
    offer = Offer.objects.get(variant__source_variant_id="RB3025-001")
    assert alert.offer == offer and alert.details == {"old": "153.00", "new": "500.00", "percent": 226.8}
    assert (offer.amount, offer.held, offer.is_stale) == (Decimal("500.00"), True, True)

    services.run_source(source=source)  # the same feed again: still held, no second alert
    offer.refresh_from_db()
    assert offer.is_stale and CatalogAlert.objects.filter(kind="PRICE_SPIKE").count() == 1

    services.acknowledge_alert(alert=alert, actor=None)
    offer.refresh_from_db()
    assert (offer.held, offer.is_stale) == (False, False) and alert.acknowledged_at is not None


def test_P3_T18_a_much_smaller_full_run_raises_catalog_drop(source, feed):
    feed["body"] = GOOD
    services.run_source(source=source)
    feed["body"] = _feed(_item("RB3025-001"))  # 2 → 1 items: 50 % fewer, limit 30 %
    services.run_source(source=source)
    alert = CatalogAlert.objects.get(kind="CATALOG_DROP")
    assert alert.details == {"before": 2, "now": 1, "percent": 50.0}


def test_P3_T18_a_source_without_a_good_run_goes_stale_once(source):
    MerchantSource.objects.filter(pk=source.pk).update(created_at=timezone.now() - timedelta(days=3))
    assert services.check_stale_sources() == 1  # full_hours 24 → stale after 48 h
    assert services.check_stale_sources() == 0  # one open alert is enough
    assert CatalogAlert.objects.get().kind == "SOURCE_STALE"
