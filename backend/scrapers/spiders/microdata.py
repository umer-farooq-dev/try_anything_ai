"""Sample spider (P3-T13): shops that mark products up with schema.org microdata or RDFa instead of JSON-LD
(common in older WooCommerce / Magento themes). Same items as the JSON-LD spider; it follows category and
product links on the source's own domain (`/product/`, `/products/`, `/item/`, `/category/`, `/collections/`)."""

from .base import JsonLdProductSpider


class MicrodataProductSpider(JsonLdProductSpider):
    name = "microdata"
    syntaxes = ("microdata", "rdfa", "json-ld")
    follow_patterns = ("*/product/*", "*/products/*", "*/item/*", "*/category/*", "*/collections/*")
