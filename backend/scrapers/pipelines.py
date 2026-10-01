"""Every item is validated as RawProductItem before it reaches the JSONL feed; invalid ones are dropped and
counted (the run reports them, docs/07 F5)."""

from pydantic import ValidationError
from scrapy.exceptions import DropItem

from apps.ingestion.schemas import RawProductItem


class ValidateRawItemPipeline:
    def __init__(self, stats):
        self.stats = stats

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler.stats)

    def process_item(self, item, spider=None):
        try:
            return RawProductItem.model_validate(dict(item)).model_dump(mode="json")
        except ValidationError as error:
            self.stats.inc_value("tryanything/items/invalid")
            raise DropItem(f"invalid RawProductItem: {error.error_count()} errors") from error
