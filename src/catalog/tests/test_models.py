from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.test import TestCase
from django.utils import timezone

from src.catalog.models import (
    Brand,
    Category,
    ImportRun,
    MerchantSource,
    Offer,
    Product,
    PublicationStatus,
    SourceProductRecord,
    Variant,
)
from src.configuration.models import Currency


class CatalogModelTests(TestCase):
    def setUp(self):
        self.currency = Currency.objects.get(code="USD")
        self.source = MerchantSource.objects.create(
            code="demo-feed", name="Demo Feed", source_type=MerchantSource.Type.AFFILIATE_FEED,
            publication_allowed=True,
        )
        self.brand = Brand.objects.create(name="Demo Brand", slug="demo-brand")
        self.category = Category.objects.create(name="Eyewear", slug="eyewear")
        self.product = Product.objects.create(
            brand=self.brand, category=self.category, primary_source=self.source,
            slug="demo-frame", name="Demo Frame", status=PublicationStatus.APPROVED,
        )
        self.variant = Variant.objects.create(
            product=self.product, source=self.source, source_sku="FRAME-001", name="Black Frame",
        )

    def test_source_record_raw_payload_cannot_be_changed(self):
        run = ImportRun.objects.create(source=self.source)
        record = SourceProductRecord.objects.create(
            source=self.source, import_run=run, external_id="P-1", content_hash="a" * 64, payload={"name": "Frame"},
        )
        record.review_status = SourceProductRecord.ReviewStatus.ACCEPTED
        record.save()
        record.payload = {"name": "Changed"}
        with self.assertRaises(ValidationError):
            record.save()

    def test_variant_and_offer_source_must_match(self):
        second_source = MerchantSource.objects.create(
            code="other-feed", name="Other Feed", source_type=MerchantSource.Type.MANUAL,
        )
        offer = Offer(
            variant=self.variant, source=second_source, external_offer_id="O-1", original_price="199.99",
            currency=self.currency, affiliate_url="https://merchant.example.test/item",
        )
        with self.assertRaises(ValidationError):
            offer.full_clean()

    def test_source_sku_and_offer_external_id_are_unique_per_source(self):
        with transaction.atomic():
            with self.assertRaises(IntegrityError):
                Variant.objects.create(product=self.product, source=self.source, source_sku="FRAME-001")
        Offer.objects.create(
            variant=self.variant, source=self.source, external_offer_id="O-1", original_price="199.99",
            currency=self.currency, affiliate_url="https://merchant.example.test/item",
        )
        with transaction.atomic():
            with self.assertRaises(IntegrityError):
                Offer.objects.create(
                    variant=self.variant, source=self.source, external_offer_id="O-1", original_price="200",
                    currency=self.currency, affiliate_url="https://merchant.example.test/item",
                )

    def test_published_product_requires_publication_permission(self):
        self.source.publication_allowed = False
        self.source.save(update_fields=["publication_allowed"])
        self.product.status = PublicationStatus.PUBLISHED
        with self.assertRaises(ValidationError):
            self.product.full_clean()

    def test_stale_offer_is_reported_without_mutating_original_currency(self):
        offer = Offer.objects.create(
            variant=self.variant, source=self.source, external_offer_id="O-2", original_price="42.1250",
            currency=self.currency, affiliate_url="https://merchant.example.test/item",
            valid_until=timezone.now() - timedelta(minutes=1),
        )
        self.assertTrue(offer.is_stale)
        self.assertEqual(str(offer.original_price), "42.1250")
