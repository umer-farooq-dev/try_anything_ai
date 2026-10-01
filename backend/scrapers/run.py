"""Subprocess entry point (docs/07 F5): `python -m scrapers.run --config source.json --out items.jsonl`.

Writes validated RawProductItem lines to --out and the crawl's HTTP/item counters to `<out>.stats.json`.
Exit codes: 0 crawled, 2 bad config / unknown spider.
"""

import argparse
import json
import sys
from pathlib import Path

from scrapy.crawler import CrawlerProcess
from scrapy.settings import Settings
from scrapy.spiderloader import SpiderLoader

from .middlewares import BUCKETS
from .settings import SourceConfig, crawl_settings


def spider_class(name: str):
    loader = SpiderLoader.from_settings(Settings({"SPIDER_MODULES": ["scrapers.spiders"]}))
    return loader.load(name)


def spider_names() -> list[str]:
    """Registered spiders (the console offers these; labels are `ingestion.spider.<name>` translation keys)."""
    return sorted(SpiderLoader.from_settings(Settings({"SPIDER_MODULES": ["scrapers.spiders"]})).list())


def crawl(config: SourceConfig, output_path: str) -> dict:
    process = CrawlerProcess(crawl_settings(config, output_path=output_path), install_root_handler=False)
    crawler = process.create_crawler(spider_class(config.spider_name))
    process.crawl(crawler, config=config)
    process.start()
    stats = crawler.stats.get_stats() if crawler.stats else {}
    summary = {
        "http_stats": {name: int(stats.get(f"tryanything/http/{name}", 0)) for name in BUCKETS},
        "items": int(stats.get("item_scraped_count", 0)),
        "invalid_items": int(stats.get("tryanything/items/invalid", 0)),
        "robots_forbidden": int(stats.get("robotstxt/forbidden", 0)),
        "finish_reason": str(stats.get("finish_reason", "")),
    }
    Path(f"{output_path}.stats.json").write_text(json.dumps(summary), encoding="utf-8")
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--out", required=True)
    args = parser.parse_args(argv)
    try:
        config = SourceConfig(**json.loads(Path(args.config).read_text(encoding="utf-8")))
        spider_class(config.spider_name)
    except (TypeError, ValueError, KeyError) as error:
        print(f"bad config: {error}", file=sys.stderr)
        return 2
    crawl(config, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
