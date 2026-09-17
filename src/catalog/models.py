from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from src.configuration.models import Currency


class PublicationStatus(models.TextChoices):
    DRAFT = "draft", "Draft"
    APPROVED = "approved", "Approved"
    PUBLISHED = "published", "Published"
    ARCHIVED = "archived", "Archived"


class Brand(models.Model):
    name = models.CharField(max_length=160, unique=True)
    slug = models.SlugField(max_length=180, unique=True)
    status = models.CharField(max_length=12, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT)
    website_url = models.URLField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Category(models.Model):
    name = models.CharField(max_length=120)
    slug = models.SlugField(max_length=140, unique=True)
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    status = models.CharField(max_length=12, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def clean(self):
        ancestor = self.parent
        while ancestor:
            if ancestor.pk == self.pk:
                raise ValidationError({"parent": "A category cannot be its own ancestor."})
            ancestor = ancestor.parent

class MerchantSource(models.Model):
    class Type(models.TextChoices):
        API = "api", "API"
        AFFILIATE_FEED = "affiliate_feed", "Affiliate feed"
        MANUAL = "manual", "Manual import"
        APPROVED_CRAWL = "approved_crawl", "Approved crawl"

    code = models.SlugField(max_length=80, unique=True)
    name = models.CharField(max_length=160)
    source_type = models.CharField(max_length=24, choices=Type.choices)
    enabled = models.BooleanField(default=True)
    publication_allowed = models.BooleanField(default=False)
    freshness_hours = models.PositiveIntegerField(default=24)
    price_change_alert_percent = models.DecimalField(max_digits=6, decimal_places=2, default=50)
    catalog_drop_alert_percent = models.DecimalField(max_digits=6, decimal_places=2, default=30)
    max_retries = models.PositiveSmallIntegerField(default=3)
    config = models.JSONField(default=dict, blank=True)
    last_successful_import_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        permissions = [("manage_source", "Can manage merchant source onboarding and imports")]

    def __str__(self):
        return self.name


class ImportRun(models.Model):
    class Status(models.TextChoices):
        QUEUED = "queued", "Queued"
        RUNNING = "running", "Running"
        COMPLETED = "completed", "Completed"
        PARTIAL = "partial", "Partial"
        FAILED = "failed", "Failed"
        ROLLED_BACK = "rolled_back", "Rolled back"

    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="import_runs")
    status = models.CharField(max_length=14, choices=Status.choices, default=Status.QUEUED)
    cursor = models.CharField(max_length=500, blank=True, default="")
    etag = models.CharField(max_length=255, blank=True, default="")
    received_count = models.PositiveIntegerField(default=0)
    created_count = models.PositiveIntegerField(default=0)
    updated_count = models.PositiveIntegerField(default=0)
    rejected_count = models.PositiveIntegerField(default=0)
    started_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    error_summary = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["source", "status", "-created_at"])]

    def __str__(self):
        return f"{self.source.code} #{self.pk} ({self.status})"


class SourceProductRecord(models.Model):
    class ReviewStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        ACCEPTED = "accepted", "Accepted"
        DEAD_LETTER = "dead_letter", "Dead letter"

    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="source_records")
    import_run = models.ForeignKey(ImportRun, on_delete=models.PROTECT, related_name="source_records")
    external_id = models.CharField(max_length=255)
    content_hash = models.CharField(max_length=64)
    payload = models.JSONField()
    review_status = models.CharField(max_length=14, choices=ReviewStatus.choices, default=ReviewStatus.PENDING)
    rejection_reason = models.TextField(blank=True, default="")
    product = models.ForeignKey("Product", null=True, blank=True, on_delete=models.PROTECT, related_name="source_records")
    variant = models.ForeignKey("Variant", null=True, blank=True, on_delete=models.PROTECT, related_name="source_records")
    received_at = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-received_at", "-pk"]
        constraints = [models.UniqueConstraint(
            fields=["source", "external_id", "content_hash"], name="source_record_content_immutable",
        )]
        indexes = [models.Index(fields=["source", "external_id"]), models.Index(fields=["review_status", "-received_at"])]

    def __str__(self):
        return f"{self.source.code}:{self.external_id}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            original = type(self).objects.only("source_id", "external_id", "content_hash", "payload").get(pk=self.pk)
            if (self.source_id, self.external_id, self.content_hash, self.payload) != (
                original.source_id, original.external_id, original.content_hash, original.payload,
            ):
                raise ValidationError("Raw source records are immutable.")
        return super().save(*args, **kwargs)


class TaxonomyMapping(models.Model):
    class Field(models.TextChoices):
        CATEGORY = "category", "Category"
        COLOR = "color", "Color"
        SIZE = "size", "Size"

    source = models.ForeignKey(MerchantSource, on_delete=models.CASCADE, related_name="taxonomy_mappings")
    field = models.CharField(max_length=16, choices=Field.choices)
    source_value = models.CharField(max_length=160)
    target_category = models.ForeignKey(Category, null=True, blank=True, on_delete=models.PROTECT, related_name="source_mappings")
    normalized_value = models.CharField(max_length=160, blank=True, default="")
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["source", "field", "source_value"], name="source_taxonomy_mapping_unique")]
        ordering = ["source__name", "field", "source_value"]

    def __str__(self):
        return f"{self.source.code} {self.field}: {self.source_value}"

    def clean(self):
        if self.field == self.Field.CATEGORY and not self.target_category_id:
            raise ValidationError({"target_category": "Category mappings need a target category."})
        if self.field != self.Field.CATEGORY and not self.normalized_value:
            raise ValidationError({"normalized_value": "This mapping needs a normalized value."})

class CatalogAlert(models.Model):
    class Kind(models.TextChoices):
        PRICE_CHANGE = "price_change", "Price change"
        CATALOG_DROP = "catalog_drop", "Catalog drop"
        SOURCE_FAILURE = "source_failure", "Source failure"

    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="catalog_alerts")
    import_run = models.ForeignKey(ImportRun, null=True, blank=True, on_delete=models.SET_NULL, related_name="alerts")
    kind = models.CharField(max_length=20, choices=Kind.choices)
    details = models.JSONField(default=dict)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    acknowledged_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.source.code}: {self.kind}"


class CatalogSnapshot(models.Model):
    import_run = models.OneToOneField(ImportRun, on_delete=models.CASCADE, related_name="snapshot")
    state = models.JSONField()
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"Snapshot for import {self.import_run_id}"


class DuplicateReview(models.Model):
    class Status(models.TextChoices):
        OPEN = "open", "Open"
        MERGED = "merged", "Merged"
        DISMISSED = "dismissed", "Dismissed"

    primary_product = models.ForeignKey("Product", on_delete=models.PROTECT, related_name="duplicate_primary_reviews")
    duplicate_product = models.ForeignKey("Product", on_delete=models.PROTECT, related_name="duplicate_candidate_reviews")
    reason = models.CharField(max_length=255)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.OPEN)
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["primary_product", "duplicate_product"], name="duplicate_product_pair_unique"),
            models.CheckConstraint(condition=~Q(primary_product=models.F("duplicate_product")), name="duplicate_products_distinct"),
        ]
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.primary_product} / {self.duplicate_product}"


class Product(models.Model):
    brand = models.ForeignKey(Brand, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    primary_source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="primary_products")
    slug = models.SlugField(max_length=220, unique=True)
    name = models.CharField(max_length=255)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=12, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT)
    quality_score = models.DecimalField(max_digits=5, decimal_places=2, default=0, validators=[MinValueValidator(0)])
    approved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="approved_products",
    )
    approved_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["name"]
        indexes = [models.Index(fields=["brand", "category", "status"])]

    def __str__(self):
        return self.name

    def clean(self):
        if self.status == PublicationStatus.PUBLISHED and not self.primary_source.publication_allowed:
            raise ValidationError({"status": "The source is not approved for publication."})

class Variant(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="variants")
    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="variants")
    source_sku = models.CharField(max_length=255)
    name = models.CharField(max_length=255, blank=True, default="")
    color = models.CharField(max_length=80, blank=True, default="")
    size = models.CharField(max_length=80, blank=True, default="")
    attributes = models.JSONField(default=dict, blank=True)
    status = models.CharField(max_length=12, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["product_id", "source_sku"]
        constraints = [models.UniqueConstraint(fields=["source", "source_sku"], name="variant_source_sku_unique")]

    def __str__(self):
        return self.name or self.source_sku


class Offer(models.Model):
    variant = models.ForeignKey(Variant, on_delete=models.CASCADE, related_name="offers")
    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="offers")
    external_offer_id = models.CharField(max_length=255)
    original_price = models.DecimalField(max_digits=14, decimal_places=4, validators=[MinValueValidator(0)])
    currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="catalog_offers")
    affiliate_url = models.URLField(max_length=1000)
    in_stock = models.BooleanField(default=True)
    valid_until = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-last_seen_at", "-pk"]
        constraints = [models.UniqueConstraint(fields=["source", "external_offer_id"], name="offer_source_external_unique")]
        indexes = [models.Index(fields=["variant", "in_stock", "last_seen_at"])]

    def __str__(self):
        return f"{self.variant} - {self.original_price} {self.currency.code}"

    @property
    def is_stale(self):
        return bool(self.valid_until and self.valid_until <= timezone.now())

    def clean(self):
        if self.variant_id and self.source_id and self.variant.source_id != self.source_id:
            raise ValidationError({"source": "An offer source must match its variant source."})

class ProductMedia(models.Model):
    class RightsStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REVOKED = "revoked", "Revoked"

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="media")
    variant = models.ForeignKey(Variant, null=True, blank=True, on_delete=models.CASCADE, related_name="media")
    source = models.ForeignKey(MerchantSource, on_delete=models.PROTECT, related_name="media")
    url = models.URLField(max_length=1000)
    checksum = models.CharField(max_length=64)
    rights_status = models.CharField(max_length=12, choices=RightsStatus.choices, default=RightsStatus.PENDING)
    alt_text = models.CharField(max_length=255, blank=True, default="")
    sort_order = models.PositiveIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["sort_order", "pk"]
        constraints = [models.UniqueConstraint(fields=["product", "checksum"], name="product_media_checksum_unique")]

    def __str__(self):
        return f"{self.product}: {self.checksum[:12]}"


class TryOnAsset(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="try_on_assets")
    variant = models.ForeignKey(Variant, null=True, blank=True, on_delete=models.CASCADE, related_name="try_on_assets")
    rights_status = models.CharField(max_length=12, choices=ProductMedia.RightsStatus.choices, default=ProductMedia.RightsStatus.PENDING)
    calibration = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Try-on asset for {self.product}"


class AssetVersion(models.Model):
    asset = models.ForeignKey(TryOnAsset, on_delete=models.CASCADE, related_name="versions")
    version = models.PositiveIntegerField()
    file_url = models.URLField(max_length=1000)
    content_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=12, choices=PublicationStatus.choices, default=PublicationStatus.DRAFT)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["asset", "version"], name="asset_version_unique")]
        ordering = ["asset_id", "-version"]

    def __str__(self):
        return f"{self.asset} v{self.version}"


class QAReview(models.Model):
    class Decision(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    asset_version = models.ForeignKey(AssetVersion, on_delete=models.CASCADE, related_name="qa_reviews")
    decision = models.CharField(max_length=12, choices=Decision.choices, default=Decision.PENDING)
    notes = models.TextField(blank=True, default="")
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.asset_version}: {self.decision}"
