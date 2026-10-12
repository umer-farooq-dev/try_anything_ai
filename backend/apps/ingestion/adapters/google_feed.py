"""Google Merchant Center product feed (the format most affiliate networks offer): RSS/Atom XML with the `g:`
namespace, or CSV/TSV with the same attribute names. One row = one variant (`id`), grouped by `item_group_id`."""

import csv
import io
from datetime import UTC, datetime

from defusedxml import ElementTree
from pydantic import ValidationError

from ..models import MerchantSource
from ..schemas import RawProductItem
from .base import AdapterError, FeedAdapter, FeedResult

IN_STOCK = {"in stock", "in_stock", "preorder", "backorder", "limited availability"}
KIDS_AGE_GROUPS = {"kids", "toddler", "infant", "newborn"}
DIMENSION_ATTRIBUTES = ("product_length", "product_width", "product_height")


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].rsplit(":", 1)[-1].strip().lower()


def _split_price(value: str) -> tuple[str, str]:
    """'153.00 EUR' → ('153.00', 'EUR'); a value without a code keeps its text for the normalizer."""
    parts = value.strip().split()
    if len(parts) >= 2 and len(parts[-1]) == 3 and parts[-1].isalpha():
        return " ".join(parts[:-1]), parts[-1].upper()
    return value.strip(), ""


def to_raw(row: dict[str, list[str]], *, fetched_at: datetime) -> dict:
    def one(name: str) -> str:
        return (row.get(name) or [""])[0].strip()

    price, currency = _split_price(one("price"))
    sale, sale_currency = _split_price(one("sale_price"))
    images = [one("image_link")] + [
        url.strip() for value in row.get("additional_image_link", []) for url in value.split(",")
    ]
    gender = "kids" if one("age_group").lower() in KIDS_AGE_GROUPS else one("gender")
    return {
        "source_product_id": one("item_group_id") or one("id"),
        "source_variant_id": one("id"),
        "url": one("link"),
        "title": one("title"),
        "brand_name": one("brand"),
        "description": one("description"),
        "category_path_raw": one("product_type") or one("google_product_category"),
        "gender_raw": gender,
        "color_raw": one("color"),
        "size_raw": one("size"),
        "gtin": one("gtin"),
        "sku": one("mpn"),
        "price": (sale or price) or None,
        "currency": sale_currency or currency,
        "compare_at_price": price if sale else None,
        "in_stock": one("availability").lower().replace("_", " ") in IN_STOCK if one("availability") else True,
        "image_urls": [url for url in images if url],
        "dimensions_raw": {name.removeprefix("product_"): one(name) for name in DIMENSION_ATTRIBUTES if one(name)},
        "affiliate_url": one("affiliate_link"),
        # <g:shipping><g:country> in XML, "US:CA:Standard:0 USD" in CSV
        "ship_countries": [
            value.split(":")[0].strip()
            for value in row.get("shipping_country", row.get("shipping", []))
            if value.split(":")[0].strip()
        ],
        "fetched_at": fetched_at,
    }


def xml_rows(body: bytes) -> list[dict[str, list[str]]]:
    try:
        root = ElementTree.fromstring(body)  # defusedxml: no entity expansion / external entities
    except Exception as exc:  # noqa: BLE001 - any parse failure means the feed is unreadable
        raise AdapterError("unreadable", f"XML: {exc}") from exc
    rows = []
    for element in root.iter():
        if _local(element.tag) in ("item", "entry"):
            row: dict[str, list[str]] = {}
            for child in element:
                row.setdefault(_local(child.tag), []).append((child.text or "").strip())
                for part in child:  # nested attributes, e.g. g:shipping/g:country → shipping_country
                    row.setdefault(f"{_local(child.tag)}_{_local(part.tag)}", []).append((part.text or "").strip())
            rows.append(row)
    return rows


def csv_rows(body: bytes) -> list[dict[str, list[str]]]:
    try:
        text = body.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = body.decode("latin-1")
    first_line = text.split("\n", 1)[0]
    reader = csv.DictReader(io.StringIO(text), delimiter="\t" if "\t" in first_line else ",")
    return [{_local(key): [value or ""] for key, value in record.items() if key} for record in reader]


class GoogleMerchantFeedAdapter(FeedAdapter):
    key = "google_feed"
    version = "1"

    def parse(self, body: bytes, *, source: MerchantSource) -> FeedResult:
        rows = xml_rows(body) if body.lstrip()[:1] == b"<" else csv_rows(body)
        fetched_at, result = datetime.now(UTC), FeedResult()
        for number, row in enumerate(rows, start=1):
            raw = to_raw(row, fetched_at=fetched_at)
            try:
                result.items.append(RawProductItem.model_validate(raw))
            except ValidationError as error:
                fields = ", ".join(str(problem["loc"][0]) for problem in error.errors())
                result.invalid.append((raw["source_variant_id"] or f"row {number}", f"invalid: {fields}"))
        return result
