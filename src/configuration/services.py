from decimal import ROUND_HALF_UP, Decimal

from django.core.cache import cache
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from .models import Currency, CurrencyRate, FeatureFlag, Language, SiteConfiguration, Translation


@transaction.atomic
def seed_defaults():
    english, _ = Language.objects.get_or_create(code="en", defaults={"name": "English", "native_name": "English"})
    usd, _ = Currency.objects.get_or_create(code="USD", defaults={"name": "US dollar", "symbol": "$"})
    config, _ = SiteConfiguration.objects.get_or_create(pk=1, defaults={"default_language": english, "default_currency": usd})
    return config


def public_configuration(language_code=None):
    config = SiteConfiguration.objects.select_related("default_language", "default_currency").get(pk=1)
    active_language = Language.objects.filter(code=language_code, enabled=True).first() or config.default_language
    return {
        "default_language": config.default_language.code,
        "default_currency": config.default_currency.code,
        "active_language": active_language.code,
        "direction": active_language.direction,
        "languages": list(Language.objects.filter(enabled=True).values("code", "name", "native_name", "direction")),
        "currencies": list(Currency.objects.filter(enabled=True).values("code", "name", "symbol", "minor_units", "symbol_position")),
        "rates": list(CurrencyRate.objects.filter(
            enabled=True, effective_at__lte=timezone.now(),
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=timezone.now())).select_related(
            "base_currency", "quote_currency",
        )),
    }


def translated_text(key, language="en"):
    version = cache.get("translations:version", 1)
    cache_key = f"translations:{version}:{language}:{key}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached
    values = dict(Translation.objects.filter(
        language__enabled=True,
        language__code__in=[language, "en"],
        key=key,
        status=Translation.Status.PUBLISHED,
    ).values_list("language__code", "value"))
    value = values.get(language) or values.get("en") or key
    cache.set(cache_key, value, timeout=3600)
    return value


def invalidate_translation_cache():
    try:
        cache.incr("translations:version")
    except ValueError:
        cache.set("translations:version", 2, timeout=None)


def convert_money(amount, base_code, quote_code, at=None):
    """Return an estimated conversion or None; never invent a missing/stale rate."""
    at = at or timezone.now()
    if base_code == quote_code:
        currency = Currency.objects.get(code=quote_code, enabled=True)
        rate_value = Decimal("1")
        effective_at = at
    else:
        rate = CurrencyRate.objects.filter(
            base_currency__code=base_code,
            quote_currency__code=quote_code,
            enabled=True,
            effective_at__lte=at,
        ).filter(Q(expires_at__isnull=True) | Q(expires_at__gt=at)).select_related("quote_currency").first()
        if rate is None:
            return None
        currency = rate.quote_currency
        rate_value = rate.rate
        effective_at = rate.effective_at
    quantum = Decimal(1).scaleb(-currency.minor_units)
    return {
        "amount": (Decimal(amount) * rate_value).quantize(quantum, rounding=ROUND_HALF_UP),
        "currency": currency.code,
        "rate": rate_value,
        "effective_at": effective_at,
        "estimated": base_code != quote_code,
    }


def feature_enabled(key):
    # Unknown and unpublished features are always off. Auth/entitlements must
    # still be checked independently by each feature's business service.
    return FeatureFlag.objects.filter(key=key, enabled=True).exists()
