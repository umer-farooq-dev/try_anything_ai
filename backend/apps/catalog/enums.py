from django.db import models


class BrandTier(models.TextChoices):
    LUXURY = "LUXURY"
    PREMIUM = "PREMIUM"
    HIGH_STREET = "HIGH_STREET"
    LOCAL = "LOCAL"


class BrandStatus(models.TextChoices):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"  # the only public status
    HIDDEN = "HIDDEN"
    TAKEN_DOWN = "TAKEN_DOWN"


class CategoryKind(models.TextChoices):
    """Drives the try-on plugin."""

    GLASSES = "GLASSES"
    SUNGLASSES = "SUNGLASSES"
    WATCH = "WATCH"
    BRACELET = "BRACELET"
    RING = "RING"
    EARRINGS = "EARRINGS"
    NECKLACE = "NECKLACE"
    BAG = "BAG"
    SHOES = "SHOES"
    CLOTHING = "CLOTHING"
    OTHER = "OTHER"


class GarmentType(models.TextChoices):
    NONE = "NONE"
    TOP = "TOP"
    BOTTOM = "BOTTOM"
    FULL_BODY = "FULL_BODY"


class TryOnMode(models.TextChoices):
    """ADR D-09. Beta is the separate `tryon_beta` boolean, never a value here."""

    NONE = "NONE"
    LIVE_2D = "LIVE_2D"
    LIVE_3D = "LIVE_3D"
    PHOTO_GENERATIVE = "PHOTO_GENERATIVE"
    SIZE_ONLY = "SIZE_ONLY"
    VIEWER_360 = "VIEWER_360"


class Gender(models.TextChoices):
    WOMEN = "WOMEN"
    MEN = "MEN"
    UNISEX = "UNISEX"
    KIDS = "KIDS"


class ProductStatus(models.TextChoices):
    IMPORTED = "IMPORTED"
    VALIDATED = "VALIDATED"
    REVIEW = "REVIEW"
    PUBLISHED = "PUBLISHED"
    STALE = "STALE"
    ARCHIVED = "ARCHIVED"


class UnpublishedReason(models.TextChoices):
    NO_PERMISSION = "NO_PERMISSION"
    NO_PRICE = "NO_PRICE"
    NO_MEDIA = "NO_MEDIA"
    NO_TAXONOMY = "NO_TAXONOMY"
    BAD_AFFILIATE_URL = "BAD_AFFILIATE_URL"
    LOW_QUALITY = "LOW_QUALITY"
    TAKEN_DOWN = "TAKEN_DOWN"  # the brand asked for removal (F10)


class ColorFamily(models.TextChoices):
    BLACK = "BLACK"
    WHITE = "WHITE"
    GREY = "GREY"
    BROWN = "BROWN"
    BEIGE = "BEIGE"
    RED = "RED"
    PINK = "PINK"
    ORANGE = "ORANGE"
    YELLOW = "YELLOW"
    GREEN = "GREEN"
    BLUE = "BLUE"
    PURPLE = "PURPLE"
    GOLD = "GOLD"
    SILVER = "SILVER"
    MULTI = "MULTI"
    OTHER = "OTHER"


class MediaRole(models.TextChoices):
    PRIMARY = "PRIMARY"
    GALLERY = "GALLERY"
    SWATCH = "SWATCH"
    LOGO = "LOGO"


class ImageClass(models.TextChoices):
    CLEAN_PRODUCT = "CLEAN_PRODUCT"
    ON_MODEL = "ON_MODEL"
    MULTI_ITEM = "MULTI_ITEM"
    DETAIL = "DETAIL"
    UNKNOWN = "UNKNOWN"


class MediaView(models.TextChoices):
    """ADR-040: which side of the garment a product photo shows (photo try-on uses BACK for the back picture)."""

    FRONT = "FRONT"
    BACK = "BACK"
    SIDE = "SIDE"
    UNKNOWN = "UNKNOWN"


class RightsStatus(models.TextChoices):
    UNKNOWN = "UNKNOWN"
    PENDING = "PENDING"
    APPROVED = "APPROVED"
    RESTRICTED = "RESTRICTED"
    REVOKED = "REVOKED"


class DimensionKey(models.TextChoices):
    LENS_WIDTH_MM = "LENS_WIDTH_MM"
    LENS_HEIGHT_MM = "LENS_HEIGHT_MM"
    BRIDGE_MM = "BRIDGE_MM"
    TEMPLE_MM = "TEMPLE_MM"
    FRAME_WIDTH_MM = "FRAME_WIDTH_MM"
    CASE_DIAMETER_MM = "CASE_DIAMETER_MM"
    CASE_THICKNESS_MM = "CASE_THICKNESS_MM"
    LUG_WIDTH_MM = "LUG_WIDTH_MM"
    STRAP_WIDTH_MM = "STRAP_WIDTH_MM"
    EARRING_DROP_MM = "EARRING_DROP_MM"


class DimensionSource(models.TextChoices):
    SOURCE = "SOURCE"
    MANUAL = "MANUAL"
    PARTNER = "PARTNER"


class DuplicateReason(models.TextChoices):
    SAME_GTIN = "SAME_GTIN"
    SAME_SKU = "SAME_SKU"
    SIMILAR_TITLE_IMAGE = "SIMILAR_TITLE_IMAGE"


class DuplicateStatus(models.TextChoices):
    OPEN = "OPEN"
    MERGED = "MERGED"
    DISMISSED = "DISMISSED"
