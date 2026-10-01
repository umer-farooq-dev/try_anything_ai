"""Read side of localization: translated text, enabled values, request locale (ADR-025/026/027)."""

from dataclasses import dataclass

from django.conf import settings
from django.core.cache import cache
from django.db.models import Count, OuterRef, Q, Subquery
from django.utils import timezone
from django.utils.translation.trans_real import parse_accept_lang_header

from .enums import TranslationStatus
from .models import Country, Currency, CurrencyRate, Language, LocalizationSettings, Translation, TranslationKey

VERSION_KEY = "l10n:version"


def _version() -> int:
    return cache.get_or_set(VERSION_KEY, 1, None) or 1


def _cached(name: str, build):
    key = f"l10n:{_version()}:{name}"
    value = cache.get(key)
    if value is None:
        value = build()
        cache.set(key, value, 3600)
    return value


def languages() -> dict[str, Language]:
    return _cached("languages", lambda: {lang.code: lang for lang in Language.objects.filter(enabled=True)})


def currencies() -> dict[str, Currency]:
    """All currencies, disabled included: stored offers/prices may use a currency no longer offered for display."""
    return _cached("currencies", lambda: {c.code: c for c in Currency.objects.all()})


def countries() -> dict[str, Country]:
    return _cached(
        "countries",
        lambda: {
            c.code: c
            for c in Country.objects.filter(enabled=True).select_related("default_language", "default_currency")
        },
    )


def defaults() -> tuple[str, str]:
    def build():
        row = LocalizationSettings.objects.select_related("default_language", "default_currency").get(id=1)
        return row.default_language.code, row.default_currency.code

    return _cached("defaults", build)


def _catalog(language: str) -> dict[str, str]:
    def build():
        rows = Translation.objects.filter(language__code=language, status=TranslationStatus.PUBLISHED)
        return {
            f"{ns}.{key}": value
            for ns, key, value in rows.values_list("translation_key__namespace", "translation_key__key", "value")
        }

    return _cached(f"catalog:{language}", build)


def _sources() -> dict[str, str]:
    return _cached("sources", lambda: {k.full_key: k.source_text for k in TranslationKey.objects.all()})


class _Params(dict):
    def __missing__(self, name):
        return "{" + name + "}"


def t(key: str, *, language: str, default: str | None = None, **params) -> str:
    """Published text in `language` → default language → English source → `default` → the key itself."""
    text = _catalog(language).get(key) or _catalog(defaults()[0]).get(key) or _sources().get(key) or default or key
    return text.format_map(_Params(params)) if params else text


def error_message(request, code: str, default: str) -> str:
    """Hook for core's error envelope (settings.ERROR_MESSAGE_RESOLVER)."""
    locale = getattr(request, "locale", None)
    language = locale.language.code if locale else defaults()[0]
    return t(f"errors.{code.lower()}", language=language, default=default)


def current_rate(base: str, quote: str, *, at=None) -> CurrencyRate | None:
    """Latest non-expired rate for the pair; the reverse pair is used inverted when only it exists."""
    at = at or timezone.now()
    valid = Q(effective_at__lte=at) & (Q(expires_at__isnull=True) | Q(expires_at__gt=at))
    rates = CurrencyRate.objects.filter(valid, base_currency__enabled=True, quote_currency__enabled=True)
    direct = rates.filter(base_currency__code=base, quote_currency__code=quote).order_by("-effective_at").first()
    if direct:
        return direct
    reverse = rates.filter(base_currency__code=quote, quote_currency__code=base).order_by("-effective_at").first()
    if reverse:
        reverse.rate = 1 / reverse.rate
        return reverse
    return None


@dataclass(frozen=True)
class ActiveLocale:
    language: Language
    currency: Currency
    country: Country | None


class InvalidLocaleParam(ValueError):
    def __init__(self, fields: dict):
        self.fields = fields
        super().__init__(fields)


def _from_accept_language(header: str, enabled: dict) -> str | None:
    for code, _q in parse_accept_lang_header(header or ""):
        code = code.lower()
        if code in enabled:
            return code
        if code.split("-")[0] in enabled:
            return code.split("-")[0]
    return None


def resolve(request) -> ActiveLocale:
    """Resolve the viewer's preferred language, display currency and country (ADR-025, ADR-027, docs/05 §1.2).

    The URL language prefix of website pages is applied by LocalizationMiddleware on top of this preference.

    Explicit `?lang/?currency/?country` query params are validated (InvalidLocaleParam); cookies, headers
    and profile values that are not enabled are ignored.
    """
    langs, currs, ctrys = languages(), currencies(), countries()
    default_lang, default_curr = defaults()
    user = getattr(request, "user", None)
    params = request.GET

    errors = {}
    for name, enabled, normalize in (
        ("lang", langs, str.lower),
        ("currency", {c for c, v in currs.items() if v.enabled}, str.upper),
        ("country", ctrys, str.upper),
    ):
        if name in params and normalize(params[name]) not in enabled:
            errors[name] = ["Not an enabled value."]
    if errors:
        raise InvalidLocaleParam(errors)

    def first(candidates, enabled):
        return next((c for c in candidates if c and c in enabled), None)

    geo = request.META.get(settings.GEO_COUNTRY_HEADER_META) if settings.GEO_COUNTRY_HEADER_META else None
    country_code = first(
        [
            params.get("country", "").upper(),
            getattr(user, "country", ""),
            request.COOKIES.get("ta_country", "").upper(),
            (geo or "").upper(),
        ],
        ctrys,
    )
    country = ctrys.get(country_code) if country_code else None

    lang_code = first(
        [
            params.get("lang", "").lower(),
            getattr(user, "locale", ""),
            request.COOKIES.get("ta_lang", "").lower(),
            _from_accept_language(request.headers.get("Accept-Language", ""), langs),
            country.default_language.code if country and country.default_language else None,
            default_lang,
        ],
        langs,
    )

    enabled_currencies = {c for c, v in currs.items() if v.enabled}
    currency_code = first(
        [
            params.get("currency", "").upper(),
            getattr(user, "display_currency", ""),
            request.COOKIES.get("ta_currency", "").upper(),
            country.default_currency.code if country and country.default_currency else None,
            default_curr,
        ],
        enabled_currencies,
    )
    return ActiveLocale(langs[lang_code], currs[currency_code], country)


def summary() -> dict:
    """Live counts for the control dashboard."""
    default_language, default_currency = defaults()
    return {
        "languages": Language.objects.filter(enabled=True).count(),
        "currencies": Currency.objects.filter(enabled=True).count(),
        "countries": Country.objects.filter(enabled=True).count(),
        "translation_keys": TranslationKey.objects.count(),
        "default_language": languages()[default_language],
        "default_currency": currencies()[default_currency],
    }


# --- Control console (P2-T14)


def console_languages() -> list[Language]:
    """All languages (disabled too) with `published` count and `coverage` % of translation keys."""
    total = TranslationKey.objects.count() or 1
    rows = Language.objects.annotate(
        published=Count("translations", filter=Q(translations__status=TranslationStatus.PUBLISHED))
    ).order_by("code")
    for row in rows:
        row.coverage = round(row.published * 100 / total)  # type: ignore[attr-defined]
    return list(rows)


TRANSLATION_FILTERS = ("all", "missing", "draft", "outdated", "published")


def console_translations(language: Language, *, state: str = "all", search: str = ""):
    """Every key with this language's translation (value/status/outdated) for the editor, filtered."""
    mine = Translation.objects.filter(language=language, translation_key=OuterRef("pk"))
    rows = TranslationKey.objects.annotate(
        translation_id=Subquery(mine.values("id")[:1]),
        value=Subquery(mine.values("value")[:1]),
        status=Subquery(mine.values("status")[:1]),
        outdated=Subquery(mine.values("is_outdated")[:1]),
    ).order_by("namespace", "key")
    if state == "missing":
        rows = rows.filter(translation_id__isnull=True)
    elif state == "draft":
        rows = rows.filter(status=TranslationStatus.DRAFT)
    elif state == "outdated":
        rows = rows.filter(outdated=True)
    elif state == "published":
        rows = rows.filter(status=TranslationStatus.PUBLISHED)
    if search := search.strip():
        rows = rows.filter(Q(namespace__icontains=search) | Q(key__icontains=search) | Q(source_text__icontains=search))
    return rows


def console_currencies():
    return Currency.objects.order_by("code")


def console_rates():
    return CurrencyRate.objects.select_related("base_currency", "quote_currency").order_by("-effective_at", "-id")


def console_countries(search: str = ""):
    rows = Country.objects.select_related("default_language", "default_currency").order_by("name")
    if search := search.strip():
        rows = rows.filter(Q(code__iexact=search) | Q(name__icontains=search))
    return rows


def console_settings() -> LocalizationSettings:
    return LocalizationSettings.objects.select_related("default_language", "default_currency").get(id=1)


def console_language_queryset():
    return Language.objects.all()


def translation_for(language: Language, key_id: int) -> Translation | None:
    return (
        Translation.objects.select_related("translation_key", "language")
        .filter(language=language, translation_key_id=key_id)
        .first()
    )


def translation_key(key_id: int) -> TranslationKey | None:
    return TranslationKey.objects.filter(pk=key_id).first()
