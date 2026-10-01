"""What spiders and feed adapters emit (docs/04 §4 RawProductItem). Values are the source's own text."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class RawProductItem(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)

    source_product_id: str = Field(min_length=1, max_length=120)
    source_variant_id: str = Field(min_length=1, max_length=120)
    url: str
    title: str = ""
    brand_name: str = ""
    description: str = ""
    category_path_raw: str = ""
    gender_raw: str = ""
    color_raw: str = ""
    size_raw: str = ""
    gtin: str = ""
    sku: str = ""
    price: str | None = None
    currency: str = ""
    compare_at_price: str | None = None
    in_stock: bool = True
    image_urls: list[str] = Field(default_factory=list)
    dimensions_raw: dict[str, str] = Field(default_factory=dict)
    affiliate_url: str = ""
    ship_countries: list[str] = Field(default_factory=list)  # per-product shipping from a feed (ADR-027)
    fetched_at: datetime
