"""Public catalog shapes (docs/05 §1.8, §2.5). Prices stay in the offer's own currency."""

from decimal import Decimal
from urllib.parse import urlsplit

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from apps.core import storage
from apps.localization import selectors as l10n

from ..enums import BrandTier, ColorFamily, Gender, TryOnMode

REQUIRES_CONSENT = {  # docs/05 PDP `tryon.requires_consent`
    TryOnMode.LIVE_2D: ["CAMERA_LIVE"],
    TryOnMode.LIVE_3D: ["CAMERA_LIVE"],
    TryOnMode.PHOTO_GENERATIVE: ["PHOTO_UPLOAD"],
}


def money(amount, currency) -> dict | None:
    if amount is None:
        return None
    return {"amount": f"{Decimal(str(amount)):.2f}", "currency": currency}


def media_url(media) -> str:
    """Our stored copy via the CDN when the policy let us store it, else the merchant's own image."""
    return storage.public_url(media.object_key) if media.object_key else media.source_url


class MoneyOut(serializers.Serializer):
    amount = serializers.CharField()
    currency = serializers.CharField()


class MediaOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    url = serializers.SerializerMethodField()
    width = serializers.IntegerField()
    height = serializers.IntegerField()
    role = serializers.CharField()

    def get_url(self, media) -> str:
        return media_url(media)


class BrandRef(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    slug = serializers.CharField()
    name = serializers.CharField()


class CategoryRef(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    slug = serializers.CharField()
    path = serializers.CharField()
    kind = serializers.CharField()


class TryOnOut(serializers.Serializer):
    mode = serializers.CharField(source="tryon_mode")
    beta = serializers.BooleanField(source="tryon_beta")


class ProductListItem(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    slug = serializers.CharField()
    title = serializers.CharField()
    brand = BrandRef()
    category = CategoryRef()
    price = serializers.SerializerMethodField()
    compare_at = serializers.SerializerMethodField()
    in_stock = serializers.SerializerMethodField()
    image = MediaOut(source="primary_media", allow_null=True)
    tryon = TryOnOut(source="*")
    is_new = serializers.SerializerMethodField()
    colors = serializers.SerializerMethodField()

    @extend_schema_field(MoneyOut(allow_null=True))
    def get_price(self, product):
        best = product.best or {}
        return money(best.get("amount"), best.get("currency"))

    @extend_schema_field(MoneyOut(allow_null=True))
    def get_compare_at(self, product):
        best = product.best or {}
        return money(best.get("compare_at"), best.get("currency"))

    def get_in_stock(self, product) -> bool:
        return bool((product.best or {}).get("in_stock"))

    def get_is_new(self, product) -> bool:
        return product.first_seen_at >= self.context["since"]

    @extend_schema_field(serializers.ListField(child=serializers.ChoiceField(ColorFamily.choices)))
    def get_colors(self, product):
        return sorted({variant.color_family for variant in product.variants.all()})


class VariantOut(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    color_name = serializers.CharField()
    color_family = serializers.CharField()
    color_hex = serializers.CharField()
    size_label = serializers.CharField()
    in_stock = serializers.SerializerMethodField()
    price = serializers.SerializerMethodField()
    media_ids = serializers.SerializerMethodField()

    def _offer(self, variant):
        offers = variant.offers.all()  # fresh ones, in stock first then cheapest (selectors.public_product)
        return offers[0] if offers else None

    def get_in_stock(self, variant) -> bool:
        offer = self._offer(variant)
        return bool(offer and offer.in_stock)

    @extend_schema_field(MoneyOut(allow_null=True))
    def get_price(self, variant):
        offer = self._offer(variant)
        return money(offer.amount, offer.currency) if offer else None

    def get_media_ids(self, variant) -> list[str]:
        return [media.public_id for media in self.context["media"] if media.variant_id == variant.pk]


class PdpTryOnOut(serializers.Serializer):
    mode = serializers.CharField()
    beta = serializers.BooleanField()
    instructions_key = serializers.CharField()
    requires_consent = serializers.ListField(child=serializers.CharField())


class BuyOut(serializers.Serializer):
    redirect_url = serializers.CharField(allow_null=True, help_text="Signed /r/ link (P4-T05); null until then")
    merchant_domain = serializers.CharField(allow_null=True)


class ProductDetail(ProductListItem):
    description = serializers.CharField()
    gender = serializers.ChoiceField(Gender.choices)
    attributes = serializers.DictField()
    media = serializers.SerializerMethodField()
    variants = serializers.SerializerMethodField()
    offers_checked_at = serializers.SerializerMethodField()
    price_notice = serializers.SerializerMethodField()
    tryon = serializers.SerializerMethodField()  # type: ignore[assignment]
    buy = serializers.SerializerMethodField()

    def _offers(self, product):
        return [offer for variant in product.variants.all() for offer in variant.offers.all()]

    @extend_schema_field(MediaOut(many=True))
    def get_media(self, product):
        return MediaOut(self.context["media"], many=True).data

    @extend_schema_field(VariantOut(many=True))
    def get_variants(self, product):
        return VariantOut(product.variants.all(), many=True, context=self.context).data

    @extend_schema_field(serializers.DateTimeField(allow_null=True))
    def get_offers_checked_at(self, product):
        checked = [offer.checked_at for offer in self._offers(product)]
        return max(checked) if checked else None

    def get_price_notice(self, product) -> str:
        return l10n.t("catalog.price_notice", language=self.context["language"])

    @extend_schema_field(PdpTryOnOut)
    def get_tryon(self, product):
        return {
            "mode": product.tryon_mode,
            "beta": product.tryon_beta,
            "instructions_key": f"tryon.instructions.{product.tryon_mode}",
            "requires_consent": REQUIRES_CONSENT.get(product.tryon_mode, []),
        }

    @extend_schema_field(BuyOut)
    def get_buy(self, product):
        offers = sorted(self._offers(product), key=lambda offer: (not offer.in_stock, offer.amount))
        return {"redirect_url": None, "merchant_domain": urlsplit(offers[0].product_url).hostname if offers else None}


class BrandItem(BrandRef):
    tier = serializers.CharField()
    country = serializers.CharField()
    is_featured = serializers.BooleanField()
    logo = MediaOut(allow_null=True)


class BrandCategoryOut(serializers.Serializer):
    id = serializers.CharField(source="category__public_id")
    slug = serializers.CharField(source="category__slug")
    path = serializers.CharField(source="category__path")
    name = serializers.CharField(source="category__name")
    kind = serializers.CharField(source="category__kind")
    count = serializers.IntegerField()


class BrandDetail(BrandItem):
    description = serializers.CharField()
    categories = serializers.SerializerMethodField()

    @extend_schema_field(BrandCategoryOut(many=True))
    def get_categories(self, brand):
        return BrandCategoryOut(self.context["categories"], many=True).data


class CategoryNode(serializers.Serializer):
    id = serializers.CharField()
    slug = serializers.CharField()
    path = serializers.CharField()
    name = serializers.CharField()
    kind = serializers.CharField()
    children = serializers.ListField(child=serializers.DictField(), help_text="CategoryNode items")


class SuggestProduct(serializers.Serializer):
    id = serializers.CharField(source="public_id")
    slug = serializers.CharField()
    title = serializers.CharField()
    brand = BrandRef()
    image = MediaOut(source="primary_media", allow_null=True)


class SuggestOut(serializers.Serializer):
    brands = BrandRef(many=True)
    products = SuggestProduct(many=True)


class HomeOut(serializers.Serializer):
    featured_brands = BrandItem(many=True)
    new_arrivals = ProductListItem(many=True)
    categories = CategoryNode(many=True)
    banners = serializers.ListField(child=serializers.DictField())


class ProductFiltersIn(serializers.Serializer):
    """docs/05 §2.5 `/products` query; repeated params for several values."""

    brand = serializers.ListField(child=serializers.SlugField(max_length=140), required=False)
    category = serializers.CharField(max_length=255, required=False)
    q = serializers.CharField(max_length=200, required=False, allow_blank=True)
    color = serializers.ListField(child=serializers.ChoiceField(ColorFamily.choices), required=False)
    size = serializers.ListField(child=serializers.CharField(max_length=20), required=False)
    gender = serializers.ListField(child=serializers.ChoiceField(Gender.choices), required=False)
    price_min = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0), required=False)
    price_max = serializers.DecimalField(max_digits=12, decimal_places=2, min_value=Decimal(0), required=False)
    currency = serializers.CharField(max_length=3, required=False, help_text="Price filter currency; default viewer's")
    in_stock = serializers.BooleanField(required=False)
    tryon_mode = serializers.ListField(child=serializers.ChoiceField(TryOnMode.choices), required=False)
    new_arrivals = serializers.BooleanField(required=False)
    sort = serializers.ChoiceField(["newest", "price_asc", "price_desc", "relevance"], required=False)

    def validate_currency(self, value):
        if value.upper() not in l10n.currencies():
            raise serializers.ValidationError("unknown_currency")
        return value.upper()


class BrandFiltersIn(serializers.Serializer):
    q = serializers.CharField(max_length=120, required=False, allow_blank=True)
    tier = serializers.ChoiceField(BrandTier.choices, required=False)
    letter = serializers.RegexField(r"^[A-Za-z]$", required=False)


class SuggestIn(serializers.Serializer):
    q = serializers.CharField(min_length=2, max_length=100)
