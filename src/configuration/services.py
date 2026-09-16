from django.db import transaction

from .models import Currency, FeatureFlag, Language, SiteConfiguration, Translation


@transaction.atomic
def seed_defaults():
    english, _ = Language.objects.get_or_create(code="en", defaults={"name": "English", "native_name": "English"})
    usd, _ = Currency.objects.get_or_create(code="USD", defaults={"name": "US dollar", "symbol": "$"})
    config, _ = SiteConfiguration.objects.get_or_create(pk=1, defaults={"default_language": english, "default_currency": usd})
    return config


def public_configuration():
    config = SiteConfiguration.objects.select_related("default_language", "default_currency").get(pk=1)
    return {
        "default_language": config.default_language.code,
        "default_currency": config.default_currency.code,
        "languages": list(Language.objects.filter(enabled=True).values("code", "name", "native_name", "direction")),
        "currencies": list(Currency.objects.filter(enabled=True).values("code", "name", "symbol", "minor_units", "symbol_position")),
    }


def translated_text(key, language="en"):
    values = dict(Translation.objects.filter(
        language__enabled=True,
        language__code__in=[language, "en"],
        key=key,
        status=Translation.Status.PUBLISHED,
    ).values_list("language__code", "value"))
    return values.get(language) or values.get("en") or key


def feature_enabled(key):
    # Unknown and unpublished features are always off. Auth/entitlements must
    # still be checked independently by each feature's business service.
    return FeatureFlag.objects.filter(key=key, enabled=True).exists()
