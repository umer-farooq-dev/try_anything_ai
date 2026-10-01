"""Sample spider (P3-T13): Shopify stores. Many brands sell on Shopify, whose public product endpoint
`/products/<handle>.js` lists every variant with its options, SKU, barcode, price and stock — richer than the page's
JSON-LD. Collection pages lead to product pages; each product page gives the display currency and the handle.

Prices in the `.js` endpoint are in minor units (cents). Option names decide colour and size ("Color"/"Colour",
"Size"), whatever their position.
"""

import json
from datetime import UTC, datetime
from decimal import Decimal
from urllib.parse import urljoin, urlsplit

from .base import JsonLdProductSpider

COLOR_OPTIONS = {"color", "colour", "farbe", "couleur", "colore", "color/colour"}
SIZE_OPTIONS = {"size", "größe", "taille", "taglia", "talla"}


def _money(cents) -> str | None:
    return None if cents in (None, "") else f"{Decimal(int(cents)) / 100:.2f}"


def _option(variant: dict, names: list[str], wanted: set[str]) -> str:
    for position, name in enumerate(names[:3], start=1):
        if name in wanted:
            return str(variant.get(f"option{position}") or "")
    return ""


def shopify_items(data: dict, *, page_url: str, currency: str, fetched_at: datetime):
    """One RawProductItem dict per variant of a `/products/<handle>.js` document."""
    names = [str(o.get("name", "") if isinstance(o, dict) else o).strip().lower() for o in data.get("options", [])]
    gallery = [urljoin(page_url, str(src)) for src in data.get("images", []) if src]
    for variant in data.get("variants", []):
        image = (variant.get("featured_image") or {}).get("src")
        images = list(dict.fromkeys(([urljoin(page_url, image)] if image else []) + gallery))
        yield {
            "source_product_id": str(data.get("id") or data.get("handle")),
            "source_variant_id": str(variant["id"]),
            "url": f"{page_url}?variant={variant['id']}",
            "title": str(data.get("title", "")),
            "brand_name": str(data.get("vendor", "")),
            "description": str(data.get("description", "")),
            "category_path_raw": str(data.get("type", "")),
            "color_raw": _option(variant, names, COLOR_OPTIONS),
            "size_raw": _option(variant, names, SIZE_OPTIONS),
            "gtin": str(variant.get("barcode") or ""),
            "sku": str(variant.get("sku") or ""),
            "price": _money(variant.get("price")),
            "currency": currency,
            "compare_at_price": _money(variant.get("compare_at_price")),
            "in_stock": bool(variant.get("available", True)),
            "image_urls": images,
            "fetched_at": fetched_at.isoformat(),
        }


class ShopifyProductSpider(JsonLdProductSpider):
    name = "shopify"
    follow_patterns = ("*/collections/*", "*/products/*")

    def parse(self, response):
        path = urlsplit(response.url).path
        if "/products/" in path:
            handle = path.split("/products/", 1)[1].strip("/").split("/")[0]
            page_url = urljoin(response.url, f"/products/{handle}")
            currency = (
                response.css('meta[property="og:price:currency"]::attr(content)').get()
                or response.css('meta[itemprop="priceCurrency"]::attr(content)').get()
                or ""
            )
            yield self.request(f"{page_url}.js", callback=self.parse_product,
                               cb_kwargs={"page_url": page_url, "currency": currency.strip()})  # fmt: skip
        yield from self.follow_links(response)

    def parse_product(self, response, page_url: str, currency: str):
        yield from shopify_items(json.loads(response.text), page_url=page_url, currency=currency,
                                 fetched_at=datetime.now(UTC))  # fmt: skip
