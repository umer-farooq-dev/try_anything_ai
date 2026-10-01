"""The catalog's input contract: ingestion normalizes source items into this and calls
`catalog.services.upsert_from_normalized` (docs/13). It lives here because catalog never imports ingestion."""

from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from .enums import ColorFamily, DimensionKey, Gender


class NormalizedProduct(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_product_id: str
    source_variant_id: str
    product_url: str
    affiliate_url: str = ""  # "" when the source gave none or it is outside the allowed domains
    title: str = Field(min_length=1, max_length=255)
    description: str = ""  # plain text
    category_path: str  # our Category.path
    gender: Gender
    sku: str = ""
    gtin: str = ""
    color_name: str = ""
    color_family: ColorFamily
    size_label: str = ""
    amount: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    compare_at_amount: Decimal | None = None
    in_stock: bool
    ship_countries: list[str] | None = None  # overrides the source's rule when the feed says (ADR-027)
    image_urls: list[str] = Field(default_factory=list)
    dimensions: dict[DimensionKey, Decimal] = Field(default_factory=dict)  # millimetres
    fetched_at: datetime
