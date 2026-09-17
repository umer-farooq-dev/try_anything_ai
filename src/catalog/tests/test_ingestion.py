from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase

from src.catalog.models import MerchantSource, Offer, Product, SourceProductRecord
from src.catalog.services import ingest_normalized_records
from src.configuration.models import Currency


class CatalogIngestionTests(TestCase):
    def setUp(self):
        Currency.objects.get(code="USD")
        self.source = MerchantSource.objects.create(
            code="pilot-feed", name="Pilot Feed", source_type=MerchantSource.Type.AFFILIATE_FEED,
        )
        self.record = {
            "external_id": "product-1",
            "product": {
                "brand_name": "Pilot Optical", "brand_slug": "pilot-optical",
                "category_name": "Glasses", "category_slug": "glasses",
                "slug": "pilot-frame-1", "name": "Pilot Frame", "description": "A frame",
            },
            "variant": {"source_sku": "FRAME-1-BLK", "name": "Black", "color": "Black", "size": "M"},
            "offer": {
                "external_offer_id": "offer-1", "original_price": "120.00", "currency": "USD",
                "affiliate_url": "https://merchant.example.test/frames/1", "in_stock": True,
            },
        }

    def test_identical_feed_is_idempotent(self):
        first = ingest_normalized_records(self.source.pk, [self.record], actor_id="system")
        second = ingest_normalized_records(self.source.pk, [self.record], actor_id="system")
        self.assertEqual((first.created, first.rejected), (1, 0))
        self.assertEqual((second.created, second.updated, second.rejected), (0, 0, 0))
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(Offer.objects.count(), 1)
        self.assertEqual(SourceProductRecord.objects.count(), 1)

    def test_changed_feed_updates_offer_without_duplicate_catalog_records(self):
        ingest_normalized_records(self.source.pk, [self.record])
        changed = {**self.record, "offer": {**self.record["offer"], "original_price": "99.50"}}
        result = ingest_normalized_records(self.source.pk, [changed])
        self.assertEqual(result.updated, 1)
        self.assertEqual(Product.objects.count(), 1)
        self.assertEqual(Offer.objects.get().original_price, Decimal("99.5000"))
        self.assertEqual(SourceProductRecord.objects.count(), 2)

    def test_malformed_row_is_dead_letter_and_good_row_still_imports(self):
        malformed = {"external_id": "bad-1", "product": {}, "variant": {}, "offer": {}}
        result = ingest_normalized_records(self.source.pk, [malformed, self.record])
        self.assertEqual((result.created, result.rejected), (1, 1))
        rejected = SourceProductRecord.objects.get(external_id="bad-1")
        self.assertEqual(rejected.review_status, SourceProductRecord.ReviewStatus.DEAD_LETTER)
        self.assertEqual(Product.objects.count(), 1)

    def test_disabled_source_cannot_ingest(self):
        self.source.enabled = False
        self.source.save(update_fields=["enabled"])
        with self.assertRaises(ValidationError):
            ingest_normalized_records(self.source.pk, [self.record])
