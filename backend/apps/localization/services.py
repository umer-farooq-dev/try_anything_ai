"""Write side of localization. Every staff change is audited and invalidates the cached catalog."""

import hashlib
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal

from django.core.cache import cache
from django.db import transaction
from django.utils import formats, timezone, translation

from apps.core.exceptions import DomainError
from apps.core.services import record_audit

from . import selectors
from .enums import SymbolPosition, TranslationOrigin, TranslationStatus
from .models import Currency, CurrencyRate, Language, LocalizationSettings, Translation, TranslationKey
from .registry import declared_keys, placeholders


def invalidate_cache() -> None:
    try:
        cache.incr(selectors.VERSION_KEY)
    except ValueError:
        cache.set(selectors.VERSION_KEY, 2, None)


def source_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def sync_translation_keys() -> int:
    """Mirror the code registry into TranslationKey rows; changed sources flag existing translations outdated."""
    keys = declared_keys()
    for full_key, source in keys.items():
        namespace, _, key = full_key.partition(".")
        row, created = TranslationKey.objects.get_or_create(
            namespace=namespace, key=key, defaults={"source_text": source, "placeholders": placeholders(source)}
        )
        if not created and row.source_text != source:
            row.source_text, row.placeholders = source, placeholders(source)
            row.save(update_fields=["source_text", "placeholders", "updated_at"])
            row.translations.update(is_outdated=True)
    invalidate_cache()
    return len(keys)


def save_translation(
    *, translation_key: TranslationKey, language: Language, value: str, actor=None, origin=TranslationOrigin.MANUAL
) -> Translation:
    """Create or edit a DRAFT; a MACHINE value never replaces a MANUAL one (ADR-026)."""
    with transaction.atomic():
        row = Translation.objects.select_for_update().filter(translation_key=translation_key, language=language).first()
        if row and origin == TranslationOrigin.MACHINE and row.origin == TranslationOrigin.MANUAL:
            return row
        if row is None:
            row = Translation(translation_key=translation_key, language=language, version=0)
        row.value, row.origin = value, origin
        row.status, row.is_outdated = TranslationStatus.DRAFT, False
        row.source_hash = source_hash(translation_key.source_text)
        row.version += 1
        row.save()
        record_audit(
            action="translation.saved",
            target_type="localization.translation",
            target_public_id=f"{language.code}:{translation_key.full_key}",
            actor=actor,
            after={"value": value, "version": row.version, "origin": origin},
        )
    invalidate_cache()
    return row


def publish_translation(*, translation: Translation, actor=None) -> Translation:
    expected = translation.translation_key.placeholders
    if placeholders(translation.value) != sorted(expected):
        raise DomainError("VALIDATION_ERROR", fields={"value": [f"Placeholders must be exactly: {expected}"]})
    translation.status = TranslationStatus.PUBLISHED
    translation.published_by = actor
    translation.published_at = timezone.now()
    translation.save(update_fields=["status", "published_by", "published_at", "updated_at"])
    record_audit(
        action="translation.published",
        target_type="localization.translation",
        target_public_id=f"{translation.language.code}:{translation.translation_key.full_key}",
        actor=actor,
        after={"version": translation.version},
    )
    invalidate_cache()
    return translation


def set_defaults(*, language: Language | None = None, currency: Currency | None = None, actor=None):
    """Super Admin + re-auth in the console (docs/09 §3). Never rewrites stored prices, offers or invoices."""
    with transaction.atomic():
        row = LocalizationSettings.objects.select_for_update().get(id=1)
        before = {"language": row.default_language_id, "currency": row.default_currency_id}
        if language is not None:
            if not language.enabled:
                raise DomainError("VALIDATION_ERROR", fields={"language": ["The default language must be enabled."]})
            row.default_language = language
        if currency is not None:
            if not currency.enabled:
                raise DomainError("VALIDATION_ERROR", fields={"currency": ["The default currency must be enabled."]})
            row.default_currency = currency
        row.save()
        record_audit(
            action="localization.defaults_changed",
            target_type="localization.localizationsettings",
            actor=actor,
            before=before,
            after={"language": row.default_language_id, "currency": row.default_currency_id},
        )
    invalidate_cache()
    return row


def set_enabled(*, obj: Language | Currency, enabled: bool, actor=None):
    if not enabled:
        default_language, default_currency = selectors.defaults()
        if obj.code in (default_language, default_currency):
            raise DomainError("VALIDATION_ERROR", fields={"enabled": ["The default cannot be disabled."]})
    obj.enabled = enabled
    obj.save(update_fields=["enabled", "updated_at"])
    record_audit(
        action=f"{obj._meta.model_name}.{'enabled' if enabled else 'disabled'}",
        target_type=obj._meta.label_lower,
        target_public_id=obj.code,
        actor=actor,
    )
    invalidate_cache()
    return obj


def add_rate(
    *,
    base: Currency,
    quote: Currency,
    rate: Decimal,
    effective_at: datetime,
    expires_at: datetime | None = None,
    source: str = "manual",
    actor=None,
) -> CurrencyRate:
    if base == quote:
        raise DomainError("VALIDATION_ERROR", fields={"quote_currency": ["Must differ from the base currency."]})
    if rate <= 0:
        raise DomainError("VALIDATION_ERROR", fields={"rate": ["Must be greater than zero."]})
    if expires_at is not None and expires_at <= effective_at:
        raise DomainError("VALIDATION_ERROR", fields={"expires_at": ["Must be after the effective time."]})
    row = CurrencyRate.objects.create(
        base_currency=base,
        quote_currency=quote,
        rate=rate,
        effective_at=effective_at,
        expires_at=expires_at,
        source=source,
        created_by=actor,
    )
    record_audit(
        action="currency_rate.added",
        target_type="localization.currencyrate",
        target_public_id=f"{base.code}-{quote.code}",
        actor=actor,
        after={"rate": str(rate), "effective_at": effective_at.isoformat()},
    )
    return row


@dataclass(frozen=True)
class MoneyDisplay:
    original: str
    estimate: str | None = None
    rate_effective_at: datetime | None = None


def format_amount(amount: Decimal, currency: Currency, *, language: str) -> str:
    quantized = Decimal(amount).quantize(Decimal(1).scaleb(-currency.minor_units), rounding=ROUND_HALF_UP)
    with translation.override(language):
        number = formats.number_format(quantized, currency.minor_units, use_l10n=True, force_grouping=True)
    if currency.symbol_position == SymbolPosition.BEFORE:
        return f"{currency.symbol}{number}"
    return f"{number} {currency.symbol}"


def format_money(*, amount: Decimal, currency: str, language: str, display_currency: str | None = None) -> MoneyDisplay:
    """Original currency always; an 'approx.' estimate only with a fresh, enabled rate (ADR-025)."""
    all_currencies = selectors.currencies()
    original_currency = all_currencies[currency]
    original = format_amount(amount, original_currency, language=language)
    if not display_currency or display_currency == currency:
        return MoneyDisplay(original)
    rate = selectors.current_rate(currency, display_currency)
    if rate is None:
        return MoneyDisplay(original)
    converted = format_amount(Decimal(amount) * rate.rate, all_currencies[display_currency], language=language)
    estimate = selectors.t("money.approx", language=language, amount=converted)
    return MoneyDisplay(original, estimate, rate.effective_at)
