from rest_framework import serializers

from .models import Currency, Language


class LanguageSerializer(serializers.ModelSerializer):
    class Meta:
        model = Language
        fields = ["code", "name", "native_name", "direction"]


class CurrencySerializer(serializers.ModelSerializer):
    class Meta:
        model = Currency
        fields = ["code", "name", "symbol", "minor_units", "symbol_position"]


class ConfigurationSerializer(serializers.Serializer):
    default_language = serializers.CharField()
    default_currency = serializers.CharField()
    languages = LanguageSerializer(many=True)
    currencies = CurrencySerializer(many=True)
