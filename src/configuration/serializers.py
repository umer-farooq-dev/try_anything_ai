from rest_framework import serializers

from .models import Currency, CurrencyRate, Language


class LanguageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Language
        fields = ["code", "name", "native_name", "direction"]


class CurrencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Currency
        fields = ["code", "name", "symbol", "minor_units", "symbol_position"]


class CurrencyRateSerializer(serializers.ModelSerializer):
    base_currency = serializers.CharField(source="base_currency.code")
    quote_currency = serializers.CharField(source="quote_currency.code")

    class Meta:
        model = CurrencyRate
        fields = ["base_currency", "quote_currency", "rate", "source", "effective_at", "expires_at"]


class ConfigurationSerializer(serializers.Serializer):
    default_language = serializers.CharField()
    default_currency = serializers.CharField()
    active_language = serializers.CharField()
    direction = serializers.ChoiceField(choices=["ltr", "rtl"])
    languages = LanguageSerializer(many=True)
    currencies = CurrencySerializer(many=True)
    rates = CurrencyRateSerializer(many=True)
