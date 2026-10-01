import json
from decimal import Decimal
from typing import Any

import pytest
from django.utils import timezone
from django_celery_beat.models import PeriodicTask

from apps.catalog import services as catalog_services
from apps.catalog.models import Category, Offer, Product, Variant
from apps.ingestion import crawl, services

pytestmark = pytest.mark.django_db
SCHEDULE = {"price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7}


def _source(**extra):
    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    fields: dict[str, Any] = {
        "brand": brand, "name": "Ray-Ban site", "type": "ALLOWED_SCRAPE", "base_url": "https://www.ray-ban.example/",
        "allowed_domains": [], "spider_name": "jsonld", "adapter": "", "js_rendered_patterns": [],
        "schedule": SCHEDULE, "max_concurrency": 1, "download_delay_s": Decimal(2), "stale_after_hours": 48,
        "price_change_alert_percent": Decimal(50), "catalog_drop_alert_percent": Decimal(30),
        "content_language": "en", "ship_scope": "WORLDWIDE", "ship_countries": [],
    }  # fmt: skip
    return services.save_source(**(fields | extra)), fields


def _tasks(source) -> dict[str, PeriodicTask]:
    tasks = PeriodicTask.objects.filter(name__startswith=f"ingestion.sync_source:{source.public_id}:")
    return {json.loads(task.args)[1]: task for task in tasks.select_related("interval")}


def _activate(source):
    facts = {name: "" for name in services.POLICY_FACTS} | {"catalog_display_allowed": True, "robots_allows": True}
    services.save_policy(source=source, facts=facts, actor=None)
    services.move_source(source=source, to="POLICY_REVIEW", actor=None)
    services.approve_policy(source=source, expires_at=None, actor=None)
    source.refresh_from_db()


def test_P3_T07_schedules_follow_the_source_and_switch_with_its_status():
    source, fields = _source()
    tasks = _tasks(source)
    assert set(tasks) == {"PRICE_DELTA", "NEW_ARRIVALS", "FULL", "MEDIA_HEALTH"}
    assert not any(t.enabled for t in tasks.values())
    assert (tasks["MEDIA_HEALTH"].interval.every, tasks["MEDIA_HEALTH"].interval.period) == (
        SCHEDULE["media_days"],
        "days",
    )
    assert (tasks["PRICE_DELTA"].interval.every, tasks["PRICE_DELTA"].interval.period) == (30, "minutes")
    assert (tasks["FULL"].interval.every, tasks["FULL"].queue, tasks["FULL"].task) == (
        24, "ingestion", "ingestion.sync_source",
    )  # fmt: skip

    _activate(source)
    assert all(task.enabled for task in _tasks(source).values())  # approved → on
    services.move_source(source=source, to="PAUSED", actor=None)
    assert not any(task.enabled for task in _tasks(source).values())
    services.move_source(source=source, to="ACTIVE", actor=None)
    services.save_source(**(fields | {"schedule": SCHEDULE | {"price_minutes": 60}}), source=source)
    tasks = _tasks(source)
    assert tasks["PRICE_DELTA"].interval.every == 60 and tasks["PRICE_DELTA"].enabled
    services.save_policy(source=source, facts={name: "" for name in services.POLICY_FACTS}, actor=None)
    assert not any(task.enabled for task in _tasks(source).values())  # a changed policy stops the runs


def test_P3_T07_price_checks_of_websites_reread_only_known_product_pages():
    source, _ = _source()
    assert crawl.spider_config(source, "FULL").get("follow", True) is True
    assert crawl.spider_config(source, "PRICE_DELTA")["start_urls"] == []
    assert crawl.run_spider(source, "PRICE_DELTA").items == []  # nothing imported yet: no request at all
    category = Category.objects.create(name="Sunglasses", slug="sunglasses", path="sunglasses")
    product = Product.objects.create(brand=source.brand, category=category, title="Aviator", slug="aviator-1",
                                     first_seen_at=timezone.now())  # fmt: skip
    variant = Variant.objects.create(product=product, source=source, source_variant_id="RB3025")
    Offer.objects.create(variant=variant, source=source, amount=1, currency="USD", checked_at=timezone.now(),
                         product_url="https://www.ray-ban.example/p/rb3025")  # fmt: skip
    config = crawl.spider_config(source, "PRICE_DELTA")
    assert (config["start_urls"], config["follow"]) == (["https://www.ray-ban.example/p/rb3025"], False)
