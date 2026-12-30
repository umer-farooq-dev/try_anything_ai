"""Catalog labels shown on the website and in the console: one key per enum value (`catalog.<enum>.<VALUE>`)."""

from . import enums

_ENUMS = {
    "tier": enums.BrandTier,
    "brand_status": enums.BrandStatus,
    "kind": enums.CategoryKind,
    "garment": enums.GarmentType,
    "tryon_mode": enums.TryOnMode,
    "gender": enums.Gender,
    "product_status": enums.ProductStatus,
    "unpublished": enums.UnpublishedReason,
    "color": enums.ColorFamily,
    "media_role": enums.MediaRole,
    "image_class": enums.ImageClass,
    "media_view": enums.MediaView,
    "rights": enums.RightsStatus,
    "dimension": enums.DimensionKey,
    "duplicate_reason": enums.DuplicateReason,
    "duplicate_status": enums.DuplicateStatus,
}

KEYS = {
    f"catalog.{name}.{value}": str(label).replace(" Mm", " (mm)")
    for name, choices in _ENUMS.items()
    for value, label in choices.choices
}

KEYS |= {
    "catalog.price_notice": "Price and availability come from the shop and were checked at the time shown; "
    "they may have changed since.",
}
