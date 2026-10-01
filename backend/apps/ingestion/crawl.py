"""Runs a source's spider in a subprocess (docs/07 F5: the crawler never shares the worker's process or database)
and reads back its JSONL items and HTTP counters as a FeedResult."""

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from django.conf import settings
from pydantic import ValidationError

from apps.catalog import selectors as catalog_selectors

from .adapters import AdapterError, FeedResult
from .enums import RunKind
from .models import MerchantSource
from .schemas import RawProductItem

CRAWL_TIMEOUT_S = 6 * 60 * 60


def spider_config(source: MerchantSource, kind: str) -> dict:
    """PRICE_DELTA re-reads only the product pages already imported (no following); other kinds crawl from the
    source address (ADR-011: frequent runs must stay light on the merchant's site)."""
    config = {
        "source_id": source.public_id,
        "spider_name": source.spider_name,
        "base_url": source.base_url,
        "allowed_domains": source.allowed_domains,
        "js_rendered_patterns": source.js_rendered_patterns,
        "max_concurrency": source.max_concurrency,
        "download_delay_s": float(source.download_delay_s),
    }
    if kind == RunKind.PRICE_DELTA:
        config |= {"start_urls": catalog_selectors.offer_urls(source=source), "follow": False}
    return config


def run_spider(source: MerchantSource, kind: str = RunKind.FULL) -> FeedResult:
    config = spider_config(source, kind)
    if not config.get("start_urls", True):
        return FeedResult()  # a price check with nothing imported yet
    with tempfile.TemporaryDirectory(prefix="crawl-") as folder:
        config_path, out = Path(folder) / "source.json", Path(folder) / "items.jsonl"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        result = subprocess.run(  # noqa: S603 - our own module, arguments we built
            [sys.executable, "-m", "scrapers.run", "--config", str(config_path), "--out", str(out)],
            cwd=settings.BASE_DIR, capture_output=True, text=True, timeout=CRAWL_TIMEOUT_S, check=False,
        )  # fmt: skip
        if result.returncode != 0:
            raise AdapterError("crawl_failed", result.stderr[-1000:])
        feed = FeedResult(http_status=200)
        stats_path = Path(f"{out}.stats.json")
        stats = json.loads(stats_path.read_text(encoding="utf-8")) if stats_path.exists() else {}
        feed.http_stats = stats.get("http_stats", {})
        lines = out.read_text(encoding="utf-8").splitlines() if out.exists() else []
        for number, line in enumerate(lines, start=1):
            try:
                feed.items.append(RawProductItem.model_validate_json(line))
            except ValidationError:
                feed.invalid.append((f"line {number}", "invalid item"))
    return feed
