"""Scrapy settings (ADR-011). Politeness is mandatory: a source's own config can only make crawling slower.

The scrapers run in a subprocess started by the ingestion task (docs/07 F5); they never touch the database. They
receive a `SourceConfig` (JSON) and write validated RawProductItem lines (JSONL) to the output file.
"""

import os
from dataclasses import dataclass, field

USER_AGENT = "TryAnythingBot/1.0 (+{site}/pages/bot/)"
MIN_DELAY_S = 2.0
MAX_CONCURRENCY = 2


@dataclass(frozen=True)
class SourceConfig:
    """What a crawl needs from MerchantSource (sent as JSON to the subprocess)."""

    source_id: str
    spider_name: str
    base_url: str
    allowed_domains: list[str]
    js_rendered_patterns: list[str] = field(default_factory=list)
    max_concurrency: int = 1
    download_delay_s: float = MIN_DELAY_S
    start_urls: list[str] = field(default_factory=list)
    follow: bool = True  # False: read only the start URLs (price re-checks of known product pages)


def crawl_settings(config: SourceConfig, *, output_path: str, dev_cache: bool = False) -> dict:
    site = os.environ.get("PUBLIC_SITE_URL", "https://tryanything.example").rstrip("/")
    settings = {
        "BOT_NAME": "tryanything",
        "SPIDER_MODULES": ["scrapers.spiders"],
        "USER_AGENT": USER_AGENT.format(site=site),
        "ROBOTSTXT_OBEY": True,
        "AUTOTHROTTLE_ENABLED": True,
        "AUTOTHROTTLE_START_DELAY": max(MIN_DELAY_S, float(config.download_delay_s)),
        "AUTOTHROTTLE_TARGET_CONCURRENCY": 1.0,
        "DOWNLOAD_DELAY": max(MIN_DELAY_S, float(config.download_delay_s)),
        "CONCURRENT_REQUESTS_PER_DOMAIN": max(1, min(MAX_CONCURRENCY, int(config.max_concurrency))),
        "CONCURRENT_REQUESTS": max(1, min(MAX_CONCURRENCY, int(config.max_concurrency))),
        "COOKIES_ENABLED": False,
        "RETRY_TIMES": 2,
        "DOWNLOAD_TIMEOUT": 30,
        "HTTPCACHE_ENABLED": dev_cache,  # development only (ADR-011)
        "TELNETCONSOLE_ENABLED": False,
        "LOG_LEVEL": "INFO",
        "ITEM_PIPELINES": {"scrapers.pipelines.ValidateRawItemPipeline": 100},
        "FEEDS": {output_path: {"format": "jsonlines", "encoding": "utf8", "overwrite": True}},
        "DOWNLOADER_MIDDLEWARES": {"scrapers.middlewares.StatusStatsMiddleware": 950},
        "TWISTED_REACTOR": "twisted.internet.asyncioreactor.AsyncioSelectorReactor",
    }
    if config.js_rendered_patterns:  # scrapy-playwright only where the source lists JS-rendered pages
        handler = "scrapy_playwright.handler.ScrapyPlaywrightDownloadHandler"
        settings["DOWNLOAD_HANDLERS"] = {"http": handler, "https": handler}
        settings["PLAYWRIGHT_BROWSER_TYPE"] = "chromium"
    return settings
