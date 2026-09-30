from drf_spectacular.utils import extend_schema
from rest_framework import serializers
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from .. import selectors


class LanguageOut(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    native_name = serializers.CharField()
    direction = serializers.CharField()


class CurrencyOut(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    symbol = serializers.CharField()
    minor_units = serializers.IntegerField()
    symbol_position = serializers.CharField()


class CountryOut(serializers.Serializer):
    code = serializers.CharField()
    name = serializers.CharField()
    default_language = serializers.CharField(allow_null=True)
    default_currency = serializers.CharField(allow_null=True)


class ViewerOut(serializers.Serializer):
    language = serializers.CharField()
    currency = serializers.CharField()
    country = serializers.CharField(allow_null=True)


class BootstrapOut(serializers.Serializer):
    languages = LanguageOut(many=True)
    currencies = CurrencyOut(many=True)
    countries = CountryOut(many=True)
    default_language = serializers.CharField()
    default_currency = serializers.CharField()
    viewer = ViewerOut()


class BootstrapView(APIView):
    """Enabled languages, currencies and countries plus the resolved viewer locale (docs/05 §2.1)."""

    permission_classes = [AllowAny]

    @extend_schema(responses=BootstrapOut)
    def get(self, request):
        locale = request.locale
        language = locale.language.code
        default_language, default_currency = selectors.defaults()
        data = {
            "languages": list(selectors.languages().values()),
            "currencies": [c for c in selectors.currencies().values() if c.enabled],
            "countries": [
                {
                    "code": c.code,
                    "name": selectors.t(f"country.{c.code}", language=language, default=c.name),
                    "default_language": c.default_language.code if c.default_language_id else None,
                    "default_currency": c.default_currency.code if c.default_currency_id else None,
                }
                for c in selectors.countries().values()
            ],
            "default_language": default_language,
            "default_currency": default_currency,
            "viewer": {
                "language": language,
                "currency": locale.currency.code,
                "country": locale.country.code if locale.country else None,
            },
        }
        response = Response(BootstrapOut(data).data)
        response["Cache-Control"] = "private, no-store"
        return response
