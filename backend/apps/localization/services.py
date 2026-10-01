"""Write side of localization. Every staff change is audited and invalidates the cached catalog."""

import csv
import hashlib
import io
from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal
from functools import partial
from typing import Any

import waffle
from django.conf import settings
from django.core.cache import cache
from django.db import transaction
from django.utils import formats, timezone, translation
from waffle.models import Switch

from apps.core import crypto
from apps.core.exceptions import DomainError, RetryableError
from apps.core.services import record_audit

from . import providers, selectors, translatable
from .enums import MachineTranslator, SymbolPosition, TranslationOrigin, TranslationStatus
from .models import (
    Currency,
    CurrencyRate,
    Language,
    LocalizationSettings,
    MachineTranslationConfig,
    Translation,
    TranslationKey,
)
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
        raise DomainError(
            "VALIDATION_ERROR", fields={"value": ["placeholders_mismatch"]}, details={"placeholders": expected}
        )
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
                raise DomainError("VALIDATION_ERROR", fields={"language": ["must_be_enabled"]})
            row.default_language = language
        if currency is not None:
            if not currency.enabled:
                raise DomainError("VALIDATION_ERROR", fields={"currency": ["must_be_enabled"]})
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
            raise DomainError("VALIDATION_ERROR", fields={"enabled": ["default_cannot_be_disabled"]})
    obj.enabled = enabled
    obj.save(update_fields=["enabled", "updated_at"])
    record_audit(
        action=f"{obj._meta.model_name}.{'enabled' if enabled else 'disabled'}",
        target_type=obj._meta.label_lower,
        target_public_id=obj.code,
        actor=actor,
    )
    invalidate_cache()
    if enabled and isinstance(obj, Language):
        translate_missing(language=obj, actor=actor)  # F11: a language was enabled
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
        raise DomainError("VALIDATION_ERROR", fields={"quote_currency": ["same_as_base"]})
    if rate <= 0:
        raise DomainError("VALIDATION_ERROR", fields={"rate": ["must_be_positive"]})
    if expires_at is not None and expires_at <= effective_at:
        raise DomainError("VALIDATION_ERROR", fields={"expires_at": ["must_be_after_effective"]})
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


# --- Control console (P2-T14). Languages/currencies are never deleted (rows are referenced); they are disabled.


def _audit(action: str, obj, actor, before=None, after=None) -> None:
    record_audit(
        action=action,
        target_type=obj._meta.label_lower,
        target_public_id=getattr(obj, "code", str(obj.pk)),
        actor=actor,
        before=before,
        after=after,
    )


def save_language(
    *, code: str, name: str, native_name: str, direction: str, language: Language | None = None, actor=None
) -> Language:
    """Create (language=None) or edit. Codes must be ones Django's i18n engine knows (its catalogs, plural rules)."""
    code = code.strip().lower()
    if language is None:
        if code not in dict(settings.LANGUAGES):
            raise DomainError("VALIDATION_ERROR", fields={"code": ["unknown_language"]})
        if Language.objects.filter(code=code).exists():
            raise DomainError("ALREADY_EXISTS", fields={"code": ["already_exists"]})
        language = Language(code=code, enabled=False)  # added disabled: translate first, then enable
    before = {"name": language.name, "native_name": language.native_name, "direction": language.direction}
    language.name, language.native_name, language.direction = name.strip(), native_name.strip(), direction
    language.full_clean()
    language.save()
    _audit("language.saved", language, actor, before=before, after={"name": language.name, "direction": direction})
    invalidate_cache()
    return language


def save_currency(
    *, code: str, name: str, symbol: str, minor_units: int, symbol_position: str, currency=None, actor=None
) -> Currency:
    code = code.strip().upper()
    if currency is None:
        if Currency.objects.filter(code=code).exists():
            raise DomainError("ALREADY_EXISTS", fields={"code": ["already_exists"]})
        currency = Currency(code=code, enabled=False)
    before = {"name": currency.name, "symbol": currency.symbol, "minor_units": currency.minor_units}
    currency.name, currency.symbol = name.strip(), symbol.strip()
    currency.minor_units, currency.symbol_position = minor_units, symbol_position
    currency.full_clean()
    currency.save()
    after = {"name": currency.name, "symbol": currency.symbol, "minor_units": minor_units}
    _audit("currency.saved", currency, actor, before=before, after=after)
    invalidate_cache()
    return currency


def save_country(*, country, enabled: bool, default_language: str, default_currency: str, actor=None):
    """ADR-027: enabled countries appear in the viewer switcher; per-country default language/currency (optional)."""
    language = Language.objects.filter(code=default_language, enabled=True).first() if default_language else None
    currency = Currency.objects.filter(code=default_currency, enabled=True).first() if default_currency else None
    if (default_language and language is None) or (default_currency and currency is None):
        raise DomainError("VALIDATION_ERROR", fields={"default": ["must_be_enabled"]})
    before = {"enabled": country.enabled}
    country.enabled, country.default_language, country.default_currency = enabled, language, currency
    country.save()
    after = {"enabled": enabled, "default_language": default_language, "default_currency": default_currency}
    _audit("country.saved", country, actor, before=before, after=after)
    invalidate_cache()
    return country


def publish_drafts(*, language: Language, actor=None) -> tuple[int, int]:
    """Publish every DRAFT of a language; rows whose placeholders do not match stay DRAFT. → (published, skipped)."""
    published = skipped = 0
    for row in Translation.objects.filter(language=language, status=TranslationStatus.DRAFT).select_related(
        "translation_key", "language"
    ):
        try:
            publish_translation(translation=row, actor=actor)
            published += 1
        except DomainError:
            skipped += 1
    return published, skipped


# --- Machine translation (F11, ADR-026; provider chosen in the console, OQ-11 / ADR-031)

AUTO_TRANSLATE = "auto_translate"  # waffle switch, flipped on the console screen
_TASK_CHUNK = 100


def _digest(owner, entry) -> str:
    return source_hash("\n\x1f".join(getattr(owner, name) for name in entry.fields))


def _same_placeholders(source: str, target: str) -> bool:
    try:
        return placeholders(source) == placeholders(target)
    except ValueError:  # a lone "{" or "}"
        return False


@transaction.atomic
def save_machine_translation_config(
    *, provider: str, api_key: str, enabled: bool, auto_publish: bool, actor, request=None
) -> MachineTranslationConfig:
    """Console save. A blank key keeps the stored one (same provider only); turning on first tests the key."""
    config, _ = MachineTranslationConfig.objects.select_for_update().get_or_create(pk=1)
    api_key = api_key.strip()
    if provider not in MachineTranslator.values or (
        provider == MachineTranslator.FAKE and not providers.fake_allowed()
    ):
        raise DomainError("VALIDATION_ERROR", fields={"provider": ["invalid_choice"]})
    keep_key = provider == config.provider and config.has_key
    if enabled and provider != MachineTranslator.FAKE and not (api_key or keep_key):
        raise DomainError("VALIDATION_ERROR", fields={"api_key": ["required"]})
    if enabled:
        stored = config.api_key_encrypted if keep_key else ""
        try:
            providers.build(provider, stored, api_key).translate(texts=["Hello"], source_lang="en", target_lang="de")
        except providers.ProviderError as error:
            raise DomainError("VALIDATION_ERROR", fields={"api_key": [error.code]}) from error
        except RetryableError as error:
            raise DomainError("VALIDATION_ERROR", fields={"api_key": ["unavailable"]}) from error
    switch, _ = Switch.objects.get_or_create(name=AUTO_TRANSLATE)
    settings_row = LocalizationSettings.objects.select_for_update().get(id=1)
    before = {"enabled": switch.active, "provider": config.provider, "auto_publish": settings_row.auto_publish_machine}
    if api_key:
        config.api_key_encrypted = crypto.encrypt(api_key)
    elif provider != config.provider:
        config.api_key_encrypted = ""  # a key belongs to its provider
    config.provider, config.updated_by = provider, actor
    if enabled:
        config.last_error, config.last_error_at = "", None
    config.save()
    settings_row.auto_publish_machine = auto_publish
    settings_row.save(update_fields=["auto_publish_machine"])
    switch.active = enabled
    switch.save()
    record_audit(
        action="machine_translation.updated",
        target_type="localization.machinetranslationconfig",
        target_public_id=provider.lower(),
        actor=actor,
        before=before,
        after={
            "enabled": enabled,
            "provider": provider,
            "auto_publish": auto_publish,
            "credentials_changed": bool(api_key),
        },
        request=request,
    )
    return config


def request_translation(owner_type: str, idents: list[str], languages: list[str] | None = None) -> None:
    """Queue `translate_content` after commit (F11 step 2); a no-op while machine translation is off."""
    if not idents or not waffle.switch_is_active(AUTO_TRANSLATE):
        return
    from .tasks import translate_content as task

    for start in range(0, len(idents), _TASK_CHUNK):
        chunk = idents[start : start + _TASK_CHUNK]
        transaction.on_commit(partial(task.delay, owner_type, chunk, languages))


def translate_missing(*, language: Language, actor=None) -> None:
    """Console "Translate missing": every owner of every type; the task skips what is already up to date."""
    for entry in translatable.entries():
        idents = [entry.ident(owner) for owner in entry.owner_model.objects.all()]  # type: ignore[attr-defined]
        request_translation(entry.owner_type, idents, [language.code])
    record_audit(
        action="machine_translation.requested",
        target_type="localization.language",
        target_public_id=language.code,
        actor=actor,
    )


def _record_failure(code: str) -> None:
    MachineTranslationConfig.objects.filter(pk=1).update(last_error=code, last_error_at=timezone.now())


def translate_content(*, owner_type: str, idents: list[str], languages: list[str] | None = None) -> int:
    """F11 step 3: MACHINE rows for owners whose text changed. MANUAL rows are never overwritten — they are only
    flagged outdated. → number of rows written. Raises RetryableError for transient provider failures."""
    config = MachineTranslationConfig.objects.filter(pk=1).first()
    if config is None or not waffle.switch_is_active(AUTO_TRANSLATE):
        return 0
    entry = translatable.get(owner_type)
    default_language = selectors.defaults()[0]
    targets = Language.objects.filter(code__in=languages) if languages else Language.objects.filter(enabled=True)
    owners = list(entry.owner_model.objects.filter(entry.lookup(idents)))  # type: ignore[attr-defined]
    by_source: dict[str, list] = {}
    for owner in owners:  # imported text may be in any language (ADR-026); staff text is in the default one
        by_source.setdefault(entry.source_language(owner) or default_language, []).append(owner)
    auto_publish = LocalizationSettings.objects.get(id=1).auto_publish_machine
    try:
        provider = providers.build(config.provider, config.api_key_encrypted)
    except providers.ProviderError as error:
        _record_failure(error.code)
        return 0
    written = 0
    try:
        for language in targets:
            for source_language, group in by_source.items():
                if source_language != language.code:
                    written += _translate_language(entry, group, language, source_language, provider, auto_publish)
    except providers.ProviderError as error:
        _record_failure(error.code)
    if written and owner_type == "ui":
        invalidate_cache()
    if written:
        for owner in owners:
            entry.on_change(owner)
    return written


def _translate_language(entry, owners, language, source_language, provider, auto_publish) -> int:
    rows = {
        getattr(row, f"{entry.owner_field}_id"): row
        for row in entry.row_model.objects.filter(**{f"{entry.owner_field}__in": owners}, language=language)
    }
    todo = []
    for owner in owners:
        row, digest = rows.get(owner.pk), _digest(owner, entry)
        if row is not None and row.origin == TranslationOrigin.MANUAL:
            if row.source_hash != digest and not row.is_outdated:
                row.is_outdated = True
                row.save(update_fields=["is_outdated", "updated_at"])
            continue
        if row is not None and row.source_hash == digest and not row.is_outdated:
            continue
        todo.append((owner, digest))
    if not todo:
        return 0
    texts = [getattr(owner, name) for owner, _ in todo for name in entry.fields]
    translated = iter(provider.translate(texts=texts, source_lang=source_language, target_lang=language.code))
    for owner, digest in todo:
        values = {entry.fields[name]: next(translated) for name in entry.fields}
        sources = {entry.fields[name]: getattr(owner, name) for name in entry.fields}
        publish = (
            auto_publish
            and entry.auto_publish(owner)
            and all(_same_placeholders(sources[name], values[name]) for name in values)
        )
        _save_machine_row(entry, owner, language, values, digest, publish)
    return len(todo)


@transaction.atomic
def _save_machine_row(entry, owner, language, values, digest, publish) -> None:
    row = entry.row_model.objects.select_for_update().filter(**{entry.owner_field: owner}, language=language).first()
    if row is not None and row.origin == TranslationOrigin.MANUAL:
        return  # staff wrote it while the provider was busy
    row = row or entry.row_model(**{entry.owner_field: owner}, language=language, version=0)
    for name, value in values.items():
        setattr(row, name, value)
    row.origin, row.source_hash, row.is_outdated = TranslationOrigin.MACHINE, digest, False
    row.status = TranslationStatus.PUBLISHED if publish else TranslationStatus.DRAFT
    row.published_by, row.published_at = None, (timezone.now() if publish else None)
    row.version += 1
    row.save()


@transaction.atomic
def save_manual_translation(*, owner_type: str, owner, language: Language, values: dict, publish: bool, actor=None):
    """Staff wrote or edited a translation of any registered owner (console translation tab). MANUAL rows are
    never replaced by machine translation; `publish` serves it at once."""
    entry = translatable.get(owner_type)
    row: Any = entry.row_model.objects.select_for_update().filter(**{entry.owner_field: owner}, language=language)  # type: ignore[attr-defined]
    row = row.first() or entry.row_model(**{entry.owner_field: owner}, language=language, version=0)
    for name in entry.fields.values():
        setattr(row, name, str(values.get(name, "")).strip())
    row.origin, row.source_hash, row.is_outdated = TranslationOrigin.MANUAL, _digest(owner, entry), False
    row.status = TranslationStatus.PUBLISHED if publish else TranslationStatus.DRAFT
    row.published_by, row.published_at = (actor, timezone.now()) if publish else (None, None)
    row.version += 1
    row.save()
    entry.on_change(owner)
    record_audit(
        action=f"{owner_type}.translation_{'published' if publish else 'saved'}", target_type=owner_type,
        target_public_id=f"{language.code}:{entry.ident(owner)}", actor=actor,
    )  # fmt: skip
    return row


CSV_FIELDS = ["key", "source_text", "value", "status"]


def export_translations_csv(*, language: Language) -> str:
    """One row per key: translators fill `value`; import turns non-empty values into DRAFTs."""
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=CSV_FIELDS)
    writer.writeheader()
    existing = {
        row.translation_key_id: row for row in Translation.objects.filter(language=language).only("value", "status")
    }
    for key in TranslationKey.objects.all():
        row = existing.get(key.pk)
        writer.writerow(
            {
                "key": key.full_key,
                "source_text": key.source_text,
                "value": row.value if row else "",
                "status": row.status if row else "",
            }
        )
    return buffer.getvalue()


def import_translations_csv(*, language: Language, text: str, actor=None) -> dict[str, int]:
    """Saves changed, non-empty values as MANUAL drafts (publish separately). Unknown keys are skipped."""
    keys = {key.full_key: key for key in TranslationKey.objects.all()}
    current = dict(Translation.objects.filter(language=language).values_list("translation_key_id", "value"))
    counts = {"saved": 0, "unchanged": 0, "unknown": 0}
    try:
        rows = list(csv.DictReader(io.StringIO(text)))
    except csv.Error as exc:
        raise DomainError("VALIDATION_ERROR", fields={"file": ["invalid_csv"]}) from exc
    for row in rows:
        key, value = keys.get((row.get("key") or "").strip()), (row.get("value") or "").strip()
        if key is None:
            counts["unknown"] += 1
        elif not value or current.get(key.pk) == value:
            counts["unchanged"] += 1
        else:
            save_translation(translation_key=key, language=language, value=value, actor=actor)
            counts["saved"] += 1
    return counts
