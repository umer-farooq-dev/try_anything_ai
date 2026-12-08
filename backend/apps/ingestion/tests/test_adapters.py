import gzip
from datetime import UTC, datetime
from decimal import Decimal

import pytest
import requests

from apps.catalog import services as catalog_services
from apps.core.exceptions import DomainError, RetryableError
from apps.ingestion import normalizers, services
from apps.ingestion.adapters import AdapterError, get_adapter, registry
from apps.ingestion.adapters.base import download, feed_url
from apps.localization.models import Currency

pytestmark = pytest.mark.django_db

RSS = b"""<?xml version="1.0"?>
<rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel><title>Feed</title>
<item>
  <g:id>RB3025-001-58</g:id><g:item_group_id>RB3025</g:item_group_id><title>Aviator Classic</title>
  <link>https://www.ray-ban.example/rb3025?v=1</link><description>Metal frame 58[]14-135</description>
  <g:image_link>https://cdn.example/a.jpg</g:image_link>
  <g:additional_image_link>https://cdn.example/b.jpg,https://cdn.example/c.jpg</g:additional_image_link>
  <g:price>180.00 EUR</g:price><g:sale_price>153.00 EUR</g:sale_price><g:availability>in_stock</g:availability>
  <g:brand>Ray-Ban</g:brand><g:gtin>8053672000014</g:gtin><g:mpn>RB3025-001</g:mpn><g:color>Gold</g:color>
  <g:size>58</g:size><g:gender>female</g:gender><g:product_type>Women &gt; Sunglasses</g:product_type>
</item>
<item>
  <g:id>RB9506-KIDS</g:id><title>Junior Aviator</title><link>https://www.ray-ban.example/rb9506</link>
  <g:price>79.00 EUR</g:price><g:availability>out of stock</g:availability><g:age_group>kids</g:age_group>
  <g:product_type>Women &gt; Sunglasses</g:product_type>
</item>
<item><g:id></g:id><title>No id</title><link>https://www.ray-ban.example/x</link></item>
</channel></rss>"""

TSV = (
    b"id\titem_group_id\ttitle\tlink\tprice\tavailability\tproduct_type\tcolor\n"
    b"RB3447-029\tRB3447\tRound Metal\thttps://www.ray-ban.example/rb3447\t1299.00 EUR\tin stock\t"
    b"Women > Sunglasses\tBlack\n"
)


def test_F2_connector_registry_exposes_versioned_feed_adapters():
    assert registry() == [{"key": "google_feed", "kind": "FEED", "version": "1", "healthy": True}]


@pytest.fixture
def source():
    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    source = services.save_source(
        brand=brand, name="Ray-Ban feed", type="AFFILIATE_FEED",
        base_url="https://feeds.network.example/rb.xml?key={secret}", allowed_domains=["ray-ban.example"],
        spider_name="", adapter="google_feed", js_rendered_patterns=[],
        schedule={"price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7},
        max_concurrency=1, download_delay_s=Decimal(2), stale_after_hours=48,
        price_change_alert_percent=Decimal(50), catalog_drop_alert_percent=Decimal(30),
        content_language="en", ship_scope="WORLDWIDE", ship_countries=[], secret="s3cr3t-key",
    )  # fmt: skip
    sunglasses = catalog_services.save_category(
        name="Sunglasses", slug="", parent=None, kind="SUNGLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True,
    )  # fmt: skip
    services.save_category_mapping(source=source, source_category="Women > Sunglasses", category=sunglasses, actor=None)
    Currency.objects.create(code="EUR", name="Euro", symbol="€", symbol_position="AFTER")
    return source


def test_P3_T05_rss_feed_rows_become_raw_items_and_normalize(source):
    result = get_adapter("google_feed").parse(RSS, source=source)
    assert [item.source_variant_id for item in result.items] == ["RB3025-001-58", "RB9506-KIDS"]
    assert result.invalid == [("row 3", "invalid: source_product_id, source_variant_id")]
    first, kids = result.items
    assert (first.price, first.compare_at_price, first.currency, first.source_product_id) == (
        "153.00", "180.00", "EUR", "RB3025",
    )  # fmt: skip
    assert first.image_urls == ["https://cdn.example/a.jpg", "https://cdn.example/b.jpg", "https://cdn.example/c.jpg"]
    assert (kids.in_stock, kids.gender_raw, kids.source_product_id) == (False, "kids", "RB9506-KIDS")
    item = normalizers.normalize(source=source, raw=first)
    assert (item.amount, item.compare_at_amount, item.gender, item.category_path) == (
        Decimal("153.00"), Decimal("180.00"), "WOMEN", "sunglasses",
    )  # fmt: skip
    assert item.dimensions["TEMPLE_MM"] == Decimal("135.00")  # type: ignore[index]


def test_P3_T05_tsv_and_csv_feeds(source):
    (item,) = get_adapter("google_feed").parse(TSV, source=source).items
    assert (item.title, item.price, item.currency, item.color_raw) == ("Round Metal", "1299.00", "EUR", "Black")
    csv_body = TSV.decode().replace("\t", ",").encode()
    assert get_adapter("google_feed").parse(csv_body, source=source).items[0].source_variant_id == "RB3447-029"


def test_P3_T05_xml_bombs_and_unknown_adapters_are_refused(source):
    bomb = b'<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><rss>&b;</rss>'
    with pytest.raises(AdapterError) as error:
        get_adapter("google_feed").parse(bomb, source=source)
    assert error.value.code == "unreadable"
    with pytest.raises(AdapterError):
        get_adapter("nope")


class _Response:
    def __init__(self, status, body=b"", headers=None):
        self.status_code, self._body, self.headers = status, body, headers or {}

    def iter_content(self, chunk_size):
        yield self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_P3_T05_download_uses_the_secret_conditional_get_and_gzip(source, monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs["headers"]))
        return _Response(200, gzip.compress(TSV), {"ETag": '"v1"'})

    monkeypatch.setattr(requests, "get", fake_get)
    assert feed_url(source).endswith("key=s3cr3t-key") and "s3cr3t" not in source.credentials_encrypted
    body, status, cursor = download(source)
    assert body == TSV and status == 200 and cursor == {"etag": '"v1"'}
    assert calls[0][1]["User-Agent"].startswith("TryAnythingBot/1.0")

    source.last_cursor = cursor

    def not_modified(url, **kwargs):
        calls.append((url, kwargs["headers"]))
        return _Response(304)

    monkeypatch.setattr(requests, "get", not_modified)
    result = get_adapter("google_feed").fetch(source)
    assert result.not_modified and calls[-1][1]["If-None-Match"] == '"v1"'


@pytest.mark.parametrize(("status", "error"), [(403, AdapterError), (404, AdapterError), (503, RetryableError)])
def test_P3_T05_download_errors(source, monkeypatch, status, error):
    monkeypatch.setattr(requests, "get", lambda url, **kw: _Response(status))
    with pytest.raises(error):
        download(source)


def test_P3_T05_feed_types_need_an_adapter_and_secret_addresses_need_a_key(source):
    fields = {name: getattr(source, name) for name in (
        "brand", "name", "type", "base_url", "allowed_domains", "spider_name", "adapter", "js_rendered_patterns",
        "schedule", "max_concurrency", "download_delay_s", "stale_after_hours", "price_change_alert_percent",
        "catalog_drop_alert_percent", "content_language", "ship_scope", "ship_countries",
    )}  # fmt: skip
    with pytest.raises(DomainError) as missing:
        services.save_source(**(fields | {"adapter": ""}))
    assert missing.value.fields == {"adapter": ["unknown_adapter"]}
    with pytest.raises(DomainError) as no_key:
        services.save_source(**fields)  # a new source with {secret} in the address but no key
    assert no_key.value.fields == {"secret": ["secret_required"]}
    services.save_source(**fields, source=source)  # editing keeps the stored key
    services.save_source(**(fields | {"base_url": "https://feeds.network.example/open.xml"}), clear_secret=True,
                         source=source)  # fmt: skip
    source.refresh_from_db()
    assert not source.has_secret
    source.base_url = "https://feeds.network.example/rb.xml?key={secret}"  # as if the key were gone
    with pytest.raises(AdapterError) as missing_secret:
        feed_url(source)
    assert missing_secret.value.code == "missing_secret"


def test_P3_T15_feed_shipping_countries_reach_the_raw_item():
    body = (b'<rss xmlns:g="http://base.google.com/ns/1.0"><channel><item><g:id>A1</g:id>'
            b"<g:shipping><g:country>DE</g:country><g:price>0 EUR</g:price></g:shipping>"
            b"<g:shipping><g:country>AT</g:country></g:shipping></item></channel></rss>")  # fmt: skip
    from apps.ingestion.adapters.google_feed import csv_rows, to_raw, xml_rows

    now = datetime(2026, 10, 2, tzinfo=UTC)
    assert to_raw(xml_rows(body)[0], fetched_at=now)["ship_countries"] == ["DE", "AT"]
    rows = csv_rows(b"id\tshipping\nA1\tUS:CA:Overnight:16.00 USD\n")
    assert to_raw(rows[0], fetched_at=now)["ship_countries"] == ["US"]
