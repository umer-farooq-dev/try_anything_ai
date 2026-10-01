"""P3-T13: the two sample spiders, on saved copies of a Shopify store and a microdata shop."""

import json
import subprocess
import sys
import threading
from datetime import UTC, datetime
from functools import partial
from http.server import ThreadingHTTPServer
from pathlib import Path

from scrapers.run import spider_names
from scrapers.spiders.base import json_ld_products, raw_items
from scrapers.spiders.shopify import shopify_items
from scrapers.tests.test_scrapers import BACKEND, _Handler

FIXTURES = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 10, 1, tzinfo=UTC)


def _crawl(tmp_path, site: str, spider: str, start: str) -> tuple[list[dict], dict, str]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, directory=str(FIXTURES / site)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    config = {"source_id": "src_1", "spider_name": spider, "base_url": f"{base}{start}",
              "allowed_domains": ["127.0.0.1"]}  # fmt: skip
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    out = tmp_path / "items.jsonl"
    try:
        result = subprocess.run(  # noqa: S603 - our own module, fixed arguments
            [sys.executable, "-m", "scrapers.run", "--config", str(tmp_path / "config.json"), "--out", str(out)],
            cwd=BACKEND, capture_output=True, text=True, timeout=180, check=False,
        )  # fmt: skip
    finally:
        server.shutdown()
    assert result.returncode == 0, result.stderr[-2000:]
    items = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    return items, json.loads((tmp_path / "items.jsonl.stats.json").read_text(encoding="utf-8")), base


def test_P3_T13_both_sample_spiders_are_registered():
    assert {"jsonld", "microdata", "shopify"} <= set(spider_names())


def test_P3_T13_shopify_variants_options_and_minor_unit_prices():
    data = json.loads((FIXTURES / "shopify" / "products" / "aviator-classic.js").read_text(encoding="utf-8"))
    gold, black = shopify_items(data, page_url="https://shop.example/products/aviator-classic", currency="EUR",
                                fetched_at=NOW)  # fmt: skip
    assert (gold["source_product_id"], gold["source_variant_id"], gold["sku"]) == ("9001", "4001", "RB3025-001-58")
    assert (gold["price"], gold["compare_at_price"], gold["currency"]) == ("153.00", "180.00", "EUR")
    assert (gold["color_raw"], gold["size_raw"], gold["in_stock"], black["in_stock"]) == ("Gold", "58", True, False)
    assert gold["url"] == "https://shop.example/products/aviator-classic?variant=4001"
    assert black["image_urls"][0] == "https://cdn.shop.example/files/aviator-black.jpg"  # variant image first
    assert gold["image_urls"] == ["https://cdn.shop.example/files/aviator-gold.jpg",
                                  "https://cdn.shop.example/files/aviator-side.jpg"]  # fmt: skip

    data = json.loads((FIXTURES / "shopify" / "products" / "clubmaster.js").read_text(encoding="utf-8"))
    (club,) = shopify_items(data, page_url="https://shop.example/products/clubmaster", currency="EUR", fetched_at=NOW)
    assert (club["size_raw"], club["color_raw"], club["compare_at_price"], club["gtin"]) == ("51", "Tortoise", None, "")


def test_P3_T13_microdata_products():
    html = (FIXTURES / "microdata" / "item" / "round-metal").read_text(encoding="utf-8")
    url = "https://shop.example/item/round-metal"
    (product,) = json_ld_products(html, url, ("microdata", "rdfa", "json-ld"))
    (item,) = raw_items(product, page_url=url, fetched_at=NOW)
    assert (item["title"], item["brand_name"], item["sku"], item["gtin"]) == (
        "Round Metal", "Ray-Ban", "RB3447-029", "8053672611212",
    )  # fmt: skip
    assert (item["price"], item["currency"], item["color_raw"], item["in_stock"]) == ("129.00", "EUR", "Black", True)
    assert item["image_urls"] == ["https://shop.example/media/round-metal.jpg"]
    assert json_ld_products(html, url) == []  # the JSON-LD spider alone finds nothing here


def test_P3_T13_shopify_store_crawled_end_to_end(tmp_path):
    items, stats, base = _crawl(tmp_path, "shopify", "shopify", "/collections/sunglasses")
    assert {item["source_variant_id"] for item in items} == {"4001", "4003", "4002"}
    assert all(item["url"].startswith(f"{base}/products/") for item in items)  # canonical product addresses
    assert stats["invalid_items"] == 0 and stats["http_stats"]["2xx"] >= 5


def test_P3_T13_microdata_shop_crawled_end_to_end(tmp_path):
    items, stats, _ = _crawl(tmp_path, "microdata", "microdata", "/category/eyewear")
    by_sku = {item["sku"]: item for item in items}
    assert set(by_sku) == {"RB3447-029", "RB3548N-001"} and by_sku["RB3548N-001"]["in_stock"] is False
    assert stats["robots_forbidden"] == 0  # /account/ is disallowed and never requested: not a product link
