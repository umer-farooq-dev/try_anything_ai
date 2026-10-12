import threading
from decimal import Decimal
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from django.core.cache import cache

from apps.catalog.models import Category, Offer, Product, ProductDimension, ProductMedia, Variant
from apps.ingestion import services
from apps.ingestion.adapters import base as adapter_base
from apps.ingestion.models import DeadLetterRecord, MerchantSource, SourcePolicy, SourceProductRecord
from scrapers.tests.test_scrapers import _Handler

pytestmark = pytest.mark.django_db
SITE = Path(__file__).resolve().parents[3] / "scrapers" / "tests" / "fixtures" / "site"


def _item(variant: str, *, group="RB3025", title="Aviator Classic", price="153.00 EUR", color="Gold") -> str:
    return f"""<item><g:id>{variant}</g:id><g:item_group_id>{group}</g:item_group_id><title>{title}</title>
      <link>https://www.ray-ban.example/{variant}</link><description>Metal frame 58[]14-135</description>
      <g:image_link>https://cdn.example/{group}.jpg</g:image_link><g:price>{price}</g:price>
      <g:availability>in stock</g:availability><g:color>{color}</g:color>
      <g:product_type>Women &gt; Sunglasses</g:product_type></item>"""


def _feed(*items: str) -> bytes:
    body = "".join(items)
    return f'<rss xmlns:g="http://base.google.com/ns/1.0"><channel>{body}</channel></rss>'.encode()


FEED = _feed(_item("RB3025-001"), _item("RB3025-002", color="Black"), _item("RB9999", group="RB9999", price=""))


@pytest.fixture
def feed(monkeypatch):
    served = {"body": FEED}
    monkeypatch.setattr(adapter_base, "download", lambda source: (served["body"], 200, {"etag": '"v1"'}))
    return served


def _rows() -> tuple[int, ...]:
    models = (Product, Variant, Offer, ProductMedia, ProductDimension, SourceProductRecord)
    return tuple(model.objects.count() for model in models)


def test_P3_T06_the_same_feed_twice_creates_nothing_new(source, feed):
    first = services.run_source(source=source)
    assert first is not None and first.status == "PARTIAL"  # the price-less row is dead-lettered
    assert {k: first.counts[k] for k in ("fetched", "parsed", "created", "dead_lettered")} == {
        "fetched": 3, "parsed": 3, "created": 2, "dead_lettered": 1,
    }  # fmt: skip
    assert first.http_stats["2xx"] == 2  # the feed and the one product image
    product = Product.objects.get()  # both variants of RB3025 share one product
    assert (product.status, product.brand, product.variants.count()) == ("PUBLISHED", source.brand, 2)
    assert product.primary_media is not None and ProductDimension.objects.filter(product=product).count() == 3
    rows = _rows()

    second = services.run_source(source=source)
    assert second is not None and second.counts["created"] == 0 and second.counts["unchanged"] == 3
    assert _rows() == rows  # no duplicate Product / Variant / Offer / Media
    source.refresh_from_db()
    assert source.last_cursor == {"etag": '"v1"'} and source.consecutive_failures == 0
    assert (source.last_health_status, source.connector_version) == ("GREEN", "1")
    assert services.source_readiness(source)["ready"] is True


def test_P3_T06_missing_price_is_dead_lettered_and_the_rest_imported(source, feed):
    run = services.run_source(source=source)
    letter = DeadLetterRecord.objects.get()
    assert letter.record is not None and letter.record.source_variant_id == "RB9999"
    assert (letter.reason_code, letter.run) == ("MISSING_PRICE", run)
    assert Variant.objects.filter(source_variant_id__startswith="RB3025").count() == 2


def test_P3_T06_without_an_approved_policy_no_request_is_made(source, monkeypatch):
    def forbidden(_source):
        raise AssertionError("HTTP request made")

    monkeypatch.setattr(adapter_base, "download", forbidden)
    services.save_policy(source=source, facts={name: "" for name in services.POLICY_FACTS}, actor=None)
    source.refresh_from_db()
    assert services.run_source(source=source) is None  # the policy change withdrew the approval
    assert not source.runs.exists()


def test_P3_T06_a_running_source_is_not_run_twice(source, feed):
    cache.add(f"lock:source:{source.public_id}", "other-worker", 60)
    assert services.run_source(source=source) is None


def test_P3_T06_staff_edits_survive_until_the_merchant_changes_its_text(source, feed):
    services.run_source(source=source)
    product = Product.objects.get()
    product.title = "Aviator Classic — staff title"
    product.save()
    feed["body"] = _feed(_item("RB3025-001", price="149.00 EUR"), _item("RB3025-002", color="Black"))
    services.run_source(source=source)
    product.refresh_from_db()
    assert product.title == "Aviator Classic — staff title"  # only the price changed at the source
    assert Offer.objects.get(variant__source_variant_id="RB3025-001").amount == Decimal("149.00")
    feed["body"] = _feed(_item("RB3025-001", title="Aviator Classic Metal"), _item("RB3025-002", color="Black"))
    services.run_source(source=source)
    product.refresh_from_db()
    assert product.title == "Aviator Classic Metal"


def test_P3_T06_adapter_failures_fail_the_run(source, monkeypatch):
    def refuse(_source):
        raise adapter_base.AdapterError("auth_failed")

    monkeypatch.setattr(adapter_base, "download", refuse)
    run = services.run_source(source=source)
    source.refresh_from_db()
    assert run is not None and (run.status, run.error_summary, source.consecutive_failures) == (
        "FAILED", "auth_failed", 1,
    )  # fmt: skip


def test_P3_T06_allowed_website_end_to_end(source):
    """A real crawl subprocess against a local site → records → products (robots.txt obeyed)."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = MerchantSource.objects.create(  # created directly: save_source rightly refuses plain-http addresses
        brand=source.brand, name="Ray-Ban site", type="ALLOWED_SCRAPE", spider_name="jsonld",
        base_url=f"http://127.0.0.1:{server.server_port}/p/aviator", allowed_domains=["127.0.0.1"],
        ship_scope="WORLDWIDE",
    )  # fmt: skip
    SourcePolicy.objects.create(source=site)
    services.save_category_mapping(
        source=site, source_category="Women > Sunglasses",
        category=Category.objects.get(path="sunglasses"), actor=None,
    )  # fmt: skip
    services.save_policy(
        source=site, actor=None,
        facts={name: "" for name in services.POLICY_FACTS} | {"catalog_display_allowed": True, "robots_allows": True},
    )  # fmt: skip
    services.move_source(source=site, to="POLICY_REVIEW", actor=None)
    services.approve_policy(source=site, expires_at=None, actor=None)
    site.refresh_from_db()
    try:
        run = services.run_source(source=site)
    finally:
        server.shutdown()
    assert run is not None and run.status == "SUCCEEDED", run and run.error_summary
    assert run.counts["created"] == 2 and run.http_stats["2xx"] >= 1
    assert Variant.objects.filter(source=site).count() == 2


def test_P3_T13_shopify_store_imports_into_the_catalog(source):
    """The sample Shopify spider through the whole import: crawl subprocess → records → normalized products."""
    shop = Path(__file__).resolve().parents[3] / "scrapers" / "tests" / "fixtures" / "shopify"
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, directory=str(shop)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    site = MerchantSource.objects.create(
        brand=source.brand, name="Ray-Ban Shopify", type="ALLOWED_SCRAPE", spider_name="shopify",
        base_url=f"http://127.0.0.1:{server.server_port}/collections/sunglasses", allowed_domains=["127.0.0.1"],
        ship_scope="WORLDWIDE",
    )  # fmt: skip
    SourcePolicy.objects.create(source=site)
    services.save_category_mapping(
        source=site, source_category="Women > Sunglasses", category=Category.objects.get(path="sunglasses"), actor=None
    )
    services.save_policy(
        source=site, actor=None,
        facts={name: "" for name in services.POLICY_FACTS} | {"catalog_display_allowed": True, "robots_allows": True},
    )  # fmt: skip
    services.move_source(source=site, to="POLICY_REVIEW", actor=None)
    services.approve_policy(source=site, expires_at=None, actor=None)
    site.refresh_from_db()
    try:
        run = services.run_source(source=site)
    finally:
        server.shutdown()
    assert run is not None and run.status == "SUCCEEDED", run and run.error_summary
    assert run.counts["created"] == 3
    aviator = Product.objects.get(title="Aviator Classic")
    assert aviator.variants.count() == 2  # two colours of one Shopify product
    offer = Offer.objects.get(variant__sku="RB3025-001-58")
    assert (offer.amount, offer.compare_at_amount, offer.currency) == (Decimal("153.00"), Decimal("180.00"), "EUR")
    assert not Offer.objects.get(variant__sku="RB3025-002-58").in_stock
