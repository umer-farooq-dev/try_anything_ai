from datetime import timedelta
from decimal import Decimal

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from src.catalog.models import (
    AssetVersion,
    Brand,
    Category,
    MerchantSource,
    Offer,
    Product,
    ProductMedia,
    PublicationStatus,
    QAReview,
    TryOnAsset,
    Variant,
)
from src.configuration.models import Currency


class PublicCatalogAPITests(TestCase):
    def setUp(self):
        self.source = MerchantSource.objects.create(
            code="approved-feed", name="Approved Feed", source_type=MerchantSource.Type.AFFILIATE_FEED,
            publication_allowed=True,
        )
        self.brand = Brand.objects.create(name="Visible Brand", slug="visible-brand", status=PublicationStatus.PUBLISHED)
        self.category = Category.objects.create(name="Glasses", slug="glasses", status=PublicationStatus.PUBLISHED)
        self.product = Product.objects.create(
            brand=self.brand, category=self.category, primary_source=self.source, slug="visible-frame", name="Visible Frame",
            status=PublicationStatus.PUBLISHED,
        )
        self.variant = Variant.objects.create(product=self.product, source=self.source, source_sku="VISIBLE-1", name="Black")
        self.currency = Currency.objects.get(code="USD")
        Offer.objects.create(
            variant=self.variant, source=self.source, external_offer_id="visible-offer", original_price=Decimal("150.00"),
            currency=self.currency, affiliate_url="https://merchant.example.test/visible",
        )

    def test_public_listing_filters_and_excludes_unpublished_products(self):
        Product.objects.create(
            brand=self.brand, category=self.category, primary_source=self.source, slug="draft-frame", name="Draft Frame",
        )
        response = self.client.get(reverse("api:catalog-products"), {"brand": self.brand.slug, "q": "Visible"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual([item["slug"] for item in response.json()["results"]], ["visible-frame"])
        self.assertEqual(response["Cache-Control"], "public, max-age=300")

    def test_product_detail_preserves_original_currency_and_hides_stale_offer(self):
        Offer.objects.create(
            variant=self.variant, source=self.source, external_offer_id="stale-offer", original_price=Decimal("200.00"),
            currency=self.currency, affiliate_url="https://merchant.example.test/stale",
            valid_until=timezone.now() - timedelta(minutes=1),
        )
        url = reverse("api:catalog-product-detail", args=[self.product.slug])
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        offers = response.json()["variants"][0]["offers"]
        self.assertEqual(offers, [{
            "id": offers[0]["id"], "original_price": "150.0000", "currency": "USD",
            "affiliate_url": "https://merchant.example.test/visible", "in_stock": True,
            "last_seen_at": offers[0]["last_seen_at"], "is_stale": False,
        }])

    def test_catalog_etag_returns_not_modified(self):
        url = reverse("api:catalog-product-detail", args=[self.product.slug])
        first = self.client.get(url)
        second = self.client.get(url, HTTP_IF_NONE_MATCH=first["ETag"])
        self.assertEqual(second.status_code, 304)

    def test_source_permission_revocation_hides_catalog(self):
        self.source.publication_allowed = False
        self.source.save(update_fields=["publication_allowed"])
        response = self.client.get(reverse("api:catalog-products"))
        self.assertEqual(response.json()["results"], [])

    def test_try_on_config_only_returns_rights_and_qa_approved_asset_versions(self):
        asset = TryOnAsset.objects.create(product=self.product, rights_status=ProductMedia.RightsStatus.APPROVED)
        version = AssetVersion.objects.create(
            asset=asset, version=1, file_url="https://assets.example.test/frame.glb", content_hash="a" * 64,
            status=PublicationStatus.PUBLISHED,
        )
        QAReview.objects.create(asset_version=version, decision=QAReview.Decision.APPROVED)
        AssetVersion.objects.create(
            asset=asset, version=2, file_url="https://assets.example.test/unapproved.glb", content_hash="b" * 64,
            status=PublicationStatus.DRAFT,
        )
        response = self.client.get(reverse("api:catalog-try-on-config", args=[self.product.slug]))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), [{
            "asset_id": asset.pk, "version": 1, "file_url": "https://assets.example.test/frame.glb",
            "content_hash": "a" * 64, "metadata": {},
        }])
