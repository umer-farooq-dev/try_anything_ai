"""Base spider for allowed websites (ADR-011): schema.org JSON-LD `Product`/`Offer` first (extruct); a source
spider only says which links to follow and may override `extra_fields` for what JSON-LD lacks.

Pages matching the source's `js_rendered_patterns` are fetched through Playwright; everything else is plain HTTP.
"""

from collections.abc import Iterator
from datetime import UTC, datetime
from fnmatch import fnmatch
from urllib.parse import urljoin, urlsplit

import extruct
import scrapy
from w3lib.html import get_base_url

from ..settings import SourceConfig

IN_STOCK = ("InStock", "LimitedAvailability", "OnlineOnly", "InStoreOnly", "PreOrder", "PreSale")
GTIN_KEYS = ("gtin13", "gtin", "gtin14", "gtin12", "gtin8", "isbn")


def _list(value) -> list:
    return value if isinstance(value, list) else ([] if value in (None, "") else [value])


def _text(value) -> str:
    if isinstance(value, dict):
        return str(value.get("name") or value.get("@value") or "")
    if isinstance(value, list):
        return _text(value[0]) if value else ""
    return "" if value is None else str(value)


def json_ld_products(html: str, url: str, syntaxes: tuple[str, ...] = ("json-ld",)) -> list[dict]:
    """Every schema.org Product / ProductGroup in the page's JSON-LD (including @graph), or in the other extruct
    `syntaxes` asked for (microdata, rdfa) — extruct's uniform output has the same shape for all of them."""
    data = extruct.extract(html, base_url=get_base_url(html, url), syntaxes=list(syntaxes), uniform=True)
    found: list[dict] = []
    stack = [node for syntax in syntaxes for node in data.get(syntax, [])]
    while stack:
        node = stack.pop(0)
        if not isinstance(node, dict):
            continue
        stack += _list(node.get("@graph"))
        types = {str(kind).rsplit("/", 1)[-1] for kind in _list(node.get("@type"))}
        if types & {"Product", "ProductGroup"}:
            found.append(node)
    return found


def raw_items(product: dict, *, page_url: str, fetched_at: datetime) -> Iterator[dict]:
    """One RawProductItem dict per variant (ProductGroup.hasVariant) or per offer of a Product."""
    group_id = _text(product.get("productGroupID")) or _text(product.get("sku")) or page_url
    variants = _list(product.get("hasVariant")) or [product]
    for variant in variants:
        merged = {**product, **variant} if variant is not product else product
        offers = _list(merged.get("offers")) or [{}]
        for offer in offers:
            if _list(offer.get("offers")):  # AggregateOffer
                offer = _list(offer.get("offers"))[0]
            sku = _text(offer.get("sku")) or _text(merged.get("sku"))
            gtin = next((_text(merged.get(key)) for key in GTIN_KEYS if merged.get(key)), "")
            url = urljoin(page_url, _text(offer.get("url")) or _text(merged.get("url")) or page_url)
            properties = {
                _text(prop.get("name")): _text(prop.get("value"))
                for prop in _list(merged.get("additionalProperty"))
                if isinstance(prop, dict) and prop.get("name")
            }
            availability = _text(offer.get("availability")).rsplit("/", 1)[-1]
            color, size = _text(merged.get("color")), _text(merged.get("size"))
            audience = merged.get("audience")
            gender = _text(audience.get("suggestedGender")) if isinstance(audience, dict) else ""
            yield {
                "source_product_id": group_id[:120],
                "source_variant_id": (sku or gtin or f"{url}#{color}#{size}")[:120],
                "url": url,
                "title": _text(merged.get("name")),
                "brand_name": _text(merged.get("brand")),
                "description": _text(merged.get("description")),
                "category_path_raw": _text(merged.get("category")),
                "gender_raw": gender,
                "color_raw": color,
                "size_raw": size,
                "gtin": gtin,
                "sku": sku,
                "price": _text(offer.get("price")) or None,
                "currency": _text(offer.get("priceCurrency")),
                "in_stock": availability in IN_STOCK if availability else True,
                "image_urls": [urljoin(page_url, _text(image)) for image in _list(merged.get("image")) if _text(image)],
                "dimensions_raw": properties,
                "affiliate_url": "",
                "fetched_at": fetched_at.isoformat(),
            }


class JsonLdProductSpider(scrapy.Spider):
    """Generic allowed-website spider: product pages are the ones carrying JSON-LD products. Subclasses set
    `follow_patterns` (URL globs of listing/product pages to visit); by default only the start URLs are read."""

    name = "jsonld"
    follow_patterns: tuple[str, ...] = ()
    syntaxes: tuple[str, ...] = ("json-ld",)

    def __init__(self, config: SourceConfig, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.config = config
        self.allowed_domains = list(config.allowed_domains)

    def needs_browser(self, url: str) -> bool:
        return any(fnmatch(url, pattern) for pattern in self.config.js_rendered_patterns)

    def request(self, url: str, **kwargs) -> scrapy.Request:
        meta = kwargs.pop("meta", {}) | ({"playwright": True} if self.needs_browser(url) else {})
        return scrapy.Request(url, meta=meta, **kwargs)

    async def start(self):
        for url in self.config.start_urls or [self.config.base_url]:
            yield self.request(url, callback=self.parse)

    def parse(self, response):
        fetched_at = datetime.now(UTC)
        for product in json_ld_products(response.text, response.url, self.syntaxes):
            yield from raw_items(product, page_url=response.url, fetched_at=fetched_at)
        yield from self.follow_links(response)

    def follow_links(self, response):
        """Links on the source's own domains that match `follow_patterns` (none when `config.follow` is off)."""
        if not self.config.follow:
            return
        for href in response.css("a::attr(href)").getall():
            url = response.urljoin(href)
            if self._allowed(url) and any(fnmatch(url, pattern) for pattern in self.follow_patterns):
                yield self.request(url, callback=self.parse)

    def _allowed(self, url: str) -> bool:
        host = (urlsplit(url).hostname or "").lower()
        return any(host == domain or host.endswith("." + domain) for domain in self.allowed_domains)
