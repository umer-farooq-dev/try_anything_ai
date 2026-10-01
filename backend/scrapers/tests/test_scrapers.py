import json
import subprocess
import sys
import threading
from datetime import UTC, datetime
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from scrapy.exceptions import DropItem
from scrapy.http import HtmlResponse

from apps.ingestion.schemas import RawProductItem
from scrapers.middlewares import bucket
from scrapers.pipelines import ValidateRawItemPipeline
from scrapers.settings import SourceConfig, crawl_settings
from scrapers.spiders.base import JsonLdProductSpider, json_ld_products, raw_items

SITE = Path(__file__).parent / "fixtures" / "site"
BACKEND = Path(__file__).resolve().parents[2]


def _config(**extra) -> SourceConfig:
    fields = {"source_id": "src_1", "spider_name": "jsonld", "base_url": "https://shop.example/p/aviator",
              "allowed_domains": ["shop.example"]}  # fmt: skip
    return SourceConfig(**(fields | extra))


def _page(name: str, url: str) -> HtmlResponse:
    return HtmlResponse(url=url, body=(SITE / "p" / name).read_bytes(), encoding="utf-8")


def test_P3_T04_politeness_cannot_be_configured_away():
    settings = crawl_settings(_config(max_concurrency=8, download_delay_s=0.1), output_path="out.jsonl")
    assert settings["ROBOTSTXT_OBEY"] is True and settings["AUTOTHROTTLE_ENABLED"] is True
    assert settings["DOWNLOAD_DELAY"] == 2.0 and settings["CONCURRENT_REQUESTS_PER_DOMAIN"] == 2
    assert settings["USER_AGENT"].startswith("TryAnythingBot/1.0 (+") and settings["HTTPCACHE_ENABLED"] is False
    assert "DOWNLOAD_HANDLERS" not in settings  # no browser unless the source lists JS-rendered pages
    browser = crawl_settings(_config(js_rendered_patterns=["*/p/*"]), output_path="out.jsonl")
    assert "scrapy_playwright" in browser["DOWNLOAD_HANDLERS"]["https"]


def test_P3_T04_json_ld_product_group_gives_one_item_per_variant():
    response = _page("aviator", "https://shop.example/p/aviator")
    products = json_ld_products(response.text, response.url)
    items = [RawProductItem.model_validate(item) for item in
             raw_items(products[0], page_url=response.url, fetched_at=datetime.now(UTC))]  # fmt: skip
    assert [(i.source_variant_id, i.in_stock) for i in items] == [("RB3025-001-58", True), ("RB3025-002-58", False)]
    first = items[0]
    assert (first.source_product_id, first.brand_name, first.gender_raw, first.gtin) == (
        "RB3025", "Ray-Ban", "female", "8053672000014",
    )  # fmt: skip
    assert (first.price, first.currency, first.url) == (
        "153.00",
        "EUR",
        "https://shop.example/p/aviator?sku=RB3025-001-58",
    )
    assert first.image_urls == ["https://shop.example/img/rb3025-gold.jpg"] and first.dimensions_raw == {
        "Bridge": "14 mm"
    }


def test_P3_T04_graph_and_aggregate_offer():
    response = _page("round", "https://shop.example/p/round")
    (item,) = list(raw_items(json_ld_products(response.text, response.url)[0], page_url=response.url,
                             fetched_at=datetime.now(UTC)))  # fmt: skip
    assert (item["sku"], item["price"], item["in_stock"], item["url"]) == (
        "RB3447-029", "1.299,00", True, "https://shop.example/p/round",
    )  # fmt: skip


def test_P3_T04_spider_follows_only_allowed_pattern_links_and_uses_a_browser_only_where_listed():
    class Spider(JsonLdProductSpider):
        name = "test_spider"
        follow_patterns = ("*/p/*",)

    spider = Spider(config=_config(js_rendered_patterns=["*/p/round*"]))
    out = list(spider.parse(_page("aviator", "https://shop.example/p/aviator")))
    requests = [entry for entry in out if not isinstance(entry, dict)]
    assert [request.url for request in requests] == ["https://shop.example/p/round"]  # not /private, not elsewhere
    assert requests[0].meta.get("playwright") is True
    assert sum(isinstance(entry, dict) for entry in out) == 2


def test_P3_T04_invalid_items_are_dropped_and_counted():
    class Stats:
        value = 0

        def inc_value(self, key):
            Stats.value += 1

    pipeline = ValidateRawItemPipeline(Stats())
    with pytest.raises(DropItem):
        pipeline.process_item({"source_product_id": "", "url": "x"})
    assert Stats.value == 1
    assert [bucket(code) for code in (200, 301, 403, 404, 429, 503, 418)] == [
        "2xx", "3xx", "403", "404", "429", "5xx", None,
    ]  # fmt: skip


class _Handler(SimpleHTTPRequestHandler):
    def guess_type(self, path):
        return "text/plain" if str(path).endswith("robots.txt") else "text/html; charset=utf-8"

    def log_message(self, *args):
        pass


def test_P3_T04_real_crawl_obeys_robots_and_writes_validated_jsonl(tmp_path):
    """End to end in a subprocess (as the ingestion task runs it) against a local site with a robots.txt."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(_Handler, directory=str(SITE)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    config = {
        "source_id": "src_1", "spider_name": "jsonld", "base_url": f"{base}/p/aviator",
        "allowed_domains": ["127.0.0.1"], "start_urls": [f"{base}/p/aviator", f"{base}/private/secret"],
    }  # fmt: skip
    (tmp_path / "config.json").write_text(json.dumps(config), encoding="utf-8")
    out = tmp_path / "items.jsonl"
    try:
        result = subprocess.run(  # noqa: S603 - our own module, fixed arguments
            [sys.executable, "-m", "scrapers.run", "--config", str(tmp_path / "config.json"), "--out", str(out)],
            cwd=BACKEND, capture_output=True, text=True, timeout=120, check=False,
        )  # fmt: skip
    finally:
        server.shutdown()
    assert result.returncode == 0, result.stderr[-2000:]
    items = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert {item["source_variant_id"] for item in items} == {"RB3025-001-58", "RB3025-002-58"}
    assert all(item["url"].startswith(base) for item in items)  # absolute, so the normalizer can check the domain
    stats = json.loads((tmp_path / "items.jsonl.stats.json").read_text(encoding="utf-8"))
    assert stats["robots_forbidden"] == 1 and stats["http_stats"]["2xx"] >= 2  # robots.txt + the product page


def test_P3_T04_unknown_spider_is_a_config_error(tmp_path):
    from scrapers.run import main

    (tmp_path / "c.json").write_text(json.dumps({**_config().__dict__, "spider_name": "nope"}), encoding="utf-8")
    assert main(["--config", str(tmp_path / "c.json"), "--out", str(tmp_path / "o.jsonl")]) == 2
