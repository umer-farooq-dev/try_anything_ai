from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from rest_framework import serializers

from src.catalog.models import AssetVersion, Brand, Category, Offer, Product, Variant
from src.configuration.models import Language
from src.services.accounts.models import AccountDeletionRequest, ConsentRecord


class LivenessSerializer(serializers.Serializer):
    status = serializers.CharField()
    service = serializers.CharField()


class ReadinessSerializer(serializers.Serializer):
    status = serializers.CharField()
    database = serializers.CharField()
    cache = serializers.CharField()
    broker = serializers.CharField()
    storage = serializers.CharField()


class ProblemSerializer(serializers.Serializer):
    type = serializers.CharField()
    status = serializers.IntegerField()
    code = serializers.CharField()
    message = serializers.CharField()
    field_errors = serializers.DictField()
    trace_id = serializers.CharField()
    retryable = serializers.BooleanField()


class MetaSerializer(serializers.Serializer):
    api_version = serializers.CharField()
    service = serializers.CharField()
    request_id_header = serializers.CharField()


class ConsentRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = ConsentRecord
        fields = ("id", "kind", "granted", "policy_version", "recorded_at")
        read_only_fields = ("id", "recorded_at")


class AccountDeletionRequestSerializer(serializers.ModelSerializer):
    class Meta:
        model = AccountDeletionRequest
        fields = ("id", "status", "requested_at", "scheduled_for", "cancelled_at")
        read_only_fields = fields


class AccountDataExportSerializer(serializers.Serializer):
    exported_at = serializers.DateTimeField()
    profile = serializers.DictField()
    consents = ConsentRecordSerializer(many=True)
    roles = serializers.ListField(child=serializers.CharField())


class AccountPreferencesSerializer(serializers.Serializer):
    preferred_language = serializers.SlugRelatedField(
        slug_field="code", queryset=Language.objects.filter(enabled=True), allow_null=True, required=False,
    )
    timezone = serializers.CharField(max_length=64, required=False)

    def validate_timezone(self, value):
        try:
            ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise serializers.ValidationError("Use a valid IANA timezone name.") from exc
        return value

    def update(self, instance, validated_data):
        for field, value in validated_data.items():
            setattr(instance, field, value)
        instance.save(update_fields=list(validated_data))
        return instance

    def create(self, validated_data):
        raise NotImplementedError


class BrandSerializer(serializers.ModelSerializer):
    class Meta:
        model = Brand
        fields = ("id", "name", "slug")


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ("id", "name", "slug", "parent_id")


class OfferSerializer(serializers.ModelSerializer):
    currency = serializers.CharField(source="currency.code")
    is_stale = serializers.BooleanField(read_only=True)

    class Meta:
        model = Offer
        fields = ("id", "original_price", "currency", "affiliate_url", "in_stock", "last_seen_at", "is_stale")


class VariantSerializer(serializers.ModelSerializer):
    offers = OfferSerializer(many=True)

    class Meta:
        model = Variant
        fields = ("id", "source_sku", "name", "color", "size", "attributes", "offers")


class ProductListSerializer(serializers.ModelSerializer):
    brand = BrandSerializer()
    category = CategorySerializer()

    class Meta:
        model = Product
        fields = ("id", "slug", "name", "brand", "category", "quality_score", "updated_at")


class ProductDetailSerializer(ProductListSerializer):
    variants = VariantSerializer(many=True)

    class Meta(ProductListSerializer.Meta):
        fields = (*ProductListSerializer.Meta.fields, "description", "variants")


class TryOnConfigSerializer(serializers.ModelSerializer):
    asset_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = AssetVersion
        fields = ("asset_id", "version", "file_url", "content_hash", "metadata")
