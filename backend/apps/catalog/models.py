"""Catalog (docs/04 §3). Products come from ingestion; publication decisions live here (docs/06 Product)."""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.contrib.postgres.indexes import GinIndex
from django.contrib.postgres.search import SearchVectorField
from django.db import models
from django.db.models import F, Q

from apps.core import storage
from apps.core.models import BaseModel, PublicIdMixin
from apps.localization.models import TranslationRow

from .enums import (
    BrandStatus,
    BrandTier,
    CategoryKind,
    ColorFamily,
    DimensionKey,
    DimensionSource,
    DuplicateReason,
    DuplicateStatus,
    GarmentType,
    Gender,
    ImageClass,
    MediaRole,
    MediaView,
    ProductStatus,
    RightsStatus,
    TryOnMode,
)


class Brand(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "brd"

    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    logo = models.ForeignKey("ProductMedia", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    country = models.CharField(max_length=2, blank=True)  # ISO 3166-1 alpha-2, validated in services
    tier = models.CharField(max_length=12, choices=BrandTier.choices, default=BrandTier.HIGH_STREET)
    status = models.CharField(max_length=10, choices=BrandStatus.choices, default=BrandStatus.DRAFT)
    is_featured = models.BooleanField(default=False)
    featured_rank = models.SmallIntegerField(null=True, blank=True)  # home ordering
    description = models.TextField(blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Category(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "cat"

    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    name = models.CharField(max_length=80)
    slug = models.SlugField(max_length=80)
    path = models.CharField(max_length=255, unique=True)  # materialised, e.g. clothing/dresses (services keep it)
    kind = models.CharField(max_length=10, choices=CategoryKind.choices, default=CategoryKind.OTHER)
    garment_type = models.CharField(max_length=9, choices=GarmentType.choices, default=GarmentType.NONE)
    default_tryon_mode = models.CharField(max_length=16, choices=TryOnMode.choices, default=TryOnMode.NONE)
    sort_order = models.SmallIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["path"]
        verbose_name_plural = "categories"
        constraints = [
            models.UniqueConstraint(fields=["parent", "slug"], name="category_slug_unique_in_parent"),
            models.UniqueConstraint(
                fields=["slug"], condition=Q(parent__isnull=True), name="category_root_slug_unique"
            ),
        ]

    def __str__(self):
        return self.path


class BrandCategory(BaseModel):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="brand_categories")
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="brand_categories")
    is_visible = models.BooleanField(default=True)
    sort_order = models.SmallIntegerField(default=0)
    product_count = models.IntegerField(default=0)  # cached, updated by service

    class Meta:
        constraints = [models.UniqueConstraint(fields=["brand", "category"], name="brand_category_unique")]

    def __str__(self):
        return f"{self.brand_id}:{self.category_id}"


class Product(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "prd"

    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=300, unique=True)  # {brand-slug}-{title-slug}-{last6 of ULID}
    description = models.TextField(blank=True)  # sanitized plain text
    gender = models.CharField(max_length=6, choices=Gender.choices, default=Gender.UNISEX)
    season = models.CharField(max_length=20, blank=True)
    status = models.CharField(max_length=9, choices=ProductStatus.choices, default=ProductStatus.IMPORTED)
    quality_score = models.SmallIntegerField(default=0)  # 0-100, catalog.services.quality
    unpublished_reasons = ArrayField(models.CharField(max_length=20), default=list, blank=True)
    tryon_mode = models.CharField(max_length=16, choices=TryOnMode.choices, default=TryOnMode.NONE)
    tryon_beta = models.BooleanField(default=False)
    primary_media = models.ForeignKey(
        "ProductMedia", null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    first_seen_at = models.DateTimeField()
    published_at = models.DateTimeField(null=True, blank=True)
    attributes = models.JSONField(default=dict, blank=True)  # {material, pattern, occasion[], formality}
    search_vector = SearchVectorField(null=True, editable=False)
    merged_into = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=Q(quality_score__gte=0) & Q(quality_score__lte=100), name="product_quality_0_100"
            ),
            models.CheckConstraint(condition=~Q(merged_into=F("pk")), name="product_not_merged_into_itself"),
        ]
        indexes = [
            models.Index(fields=["brand", "category", "status"], name="product_brand_cat_status"),
            models.Index(fields=["status", "first_seen_at"], name="product_status_first_seen"),
            GinIndex(fields=["search_vector"], name="product_search_vector"),
            GinIndex(fields=["title"], opclasses=["gin_trgm_ops"], name="product_title_trgm"),
        ]

    def __str__(self):
        return self.title


class Variant(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "var"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    source = models.ForeignKey("ingestion.MerchantSource", on_delete=models.PROTECT, related_name="+")
    source_variant_id = models.CharField(max_length=120)
    sku = models.CharField(max_length=80, blank=True)
    gtin = models.CharField(max_length=14, blank=True, db_index=True)
    color_name = models.CharField(max_length=60, blank=True)  # as the source wrote it
    color_family = models.CharField(max_length=6, choices=ColorFamily.choices, default=ColorFamily.OTHER)
    color_hex = models.CharField(max_length=7, blank=True)
    size_label = models.CharField(max_length=20, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "source_variant_id"], name="variant_source_id_unique")]

    def __str__(self):
        return self.public_id


class Offer(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "ofr"

    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="offers")
    source = models.ForeignKey("ingestion.MerchantSource", on_delete=models.PROTECT, related_name="+")
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    currency = models.CharField(max_length=3)  # must exist in localization.Currency (services)
    compare_at_amount = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    in_stock = models.BooleanField(default=True)
    product_url = models.URLField(max_length=1000)
    affiliate_url = models.URLField(max_length=2000, blank=True)
    checked_at = models.DateTimeField()
    is_stale = models.BooleanField(default=False)
    held = models.BooleanField(default=False)  # PRICE_SPIKE: kept stale until staff acknowledge the alert (ADR-028)
    ship_countries = ArrayField(models.CharField(max_length=2), null=True, blank=True)  # overrides the source rule

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["variant", "source"], name="offer_variant_source_unique"),
            models.CheckConstraint(condition=Q(amount__gte=0), name="offer_amount_not_negative"),
        ]
        indexes = [models.Index(fields=["in_stock", "is_stale"], name="offer_stock_stale")]

    def __str__(self):
        return self.public_id


class ProductMedia(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "med"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media")
    variant = models.ForeignKey(Variant, null=True, blank=True, on_delete=models.SET_NULL, related_name="media")
    role = models.CharField(max_length=7, choices=MediaRole.choices, default=MediaRole.GALLERY)
    image_class = models.CharField(max_length=13, choices=ImageClass.choices, default=ImageClass.UNKNOWN)
    image_class_manual = models.BooleanField(default=False)  # set by staff; the classifier leaves it alone
    view = models.CharField(max_length=7, choices=MediaView.choices, default=MediaView.UNKNOWN)  # ADR-040
    view_manual = models.BooleanField(default=False)  # set by staff; the detector leaves it alone
    source_url = models.URLField(max_length=2000)
    object_key = models.CharField(max_length=300, blank=True)  # stored copy, only if rights allow storing
    sha256 = models.CharField(max_length=64, db_index=True)
    width = models.IntegerField(default=0)
    height = models.IntegerField(default=0)
    rights_status = models.CharField(max_length=10, choices=RightsStatus.choices, default=RightsStatus.UNKNOWN)
    sort_order = models.SmallIntegerField(default=0)

    class Meta:
        ordering = ["sort_order", "id"]
        constraints = [models.UniqueConstraint(fields=["product", "sha256"], name="media_product_sha_unique")]

    @property
    def url(self) -> str:
        """Our stored copy via the CDN when the policy let us store it, else the merchant's own image."""
        return storage.public_url(self.object_key) if self.object_key else self.source_url

    def __str__(self):
        return self.public_id


class ProductDimension(BaseModel):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="dimensions")
    key = models.CharField(max_length=17, choices=DimensionKey.choices)
    value_mm = models.DecimalField(max_digits=7, decimal_places=2)
    source = models.CharField(max_length=7, choices=DimensionSource.choices, default=DimensionSource.SOURCE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["product", "key"], name="dimension_product_key_unique")]

    def __str__(self):
        return f"{self.product_id}:{self.key}={self.value_mm}"


class SiteSetting(BaseModel):
    """Singleton (pk=1), edited by Super Admin in System settings → Site settings (audited)."""

    new_arrival_days = models.PositiveSmallIntegerField(default=30)
    publish_min_quality = models.PositiveSmallIntegerField(default=70)
    past_due_grace_days = models.PositiveSmallIntegerField(default=3)
    renewal_reminder_days = models.PositiveSmallIntegerField(default=3)  # 0 = no renewal reminder emails
    refund_approval_threshold_amount = models.DecimalField(max_digits=12, decimal_places=2, default=100)
    refund_approval_threshold_currency = models.CharField(max_length=3, default="USD")
    homepage_config = models.JSONField(default=dict, blank=True)  # schema: catalog.selectors.homepage_config
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(id=1), name="site_setting_singleton"),
            models.CheckConstraint(condition=Q(publish_min_quality__lte=100), name="site_setting_quality_max_100"),
        ]
        permissions = [("change_homepage", "Can edit the home page merchandising")]

    def __str__(self):
        return "Site settings"


# --- Translations (ADR-026): the owner keeps the source text; only PUBLISHED rows are served


class BrandTranslation(TranslationRow):
    brand = models.ForeignKey(Brand, on_delete=models.CASCADE, related_name="translations")
    name = models.CharField(max_length=120)
    description = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["brand", "language"], name="brand_translation_unique")]

    def __str__(self):
        return f"{self.brand_id}:{self.language_id}"


class CategoryTranslation(TranslationRow):
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name="translations")
    name = models.CharField(max_length=80)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["category", "language"], name="category_translation_unique")]

    def __str__(self):
        return f"{self.category_id}:{self.language_id}"


class ProductTranslation(TranslationRow):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="translations")
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["product", "language"], name="product_translation_unique")]

    def __str__(self):
        return f"{self.product_id}:{self.language_id}"


class DuplicateCandidate(BaseModel):
    """ADR-028: two products that may be the same thing. Staff merge or dismiss; merging is never automatic."""

    primary_product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")
    duplicate_product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="+")
    reason = models.CharField(max_length=19, choices=DuplicateReason.choices)
    score = models.SmallIntegerField(default=100)  # 0-100
    status = models.CharField(max_length=9, choices=DuplicateStatus.choices, default=DuplicateStatus.OPEN)
    reviewed_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    reviewed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        constraints = [
            models.UniqueConstraint(fields=["primary_product", "duplicate_product"], name="duplicate_pair_unique")
        ]

    def __str__(self):
        return f"{self.primary_product_id}~{self.duplicate_product_id}"
