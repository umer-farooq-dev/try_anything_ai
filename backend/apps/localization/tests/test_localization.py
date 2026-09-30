import importlib
from datetime import timedelta
from decimal import Decimal

import pytest
from django.template import Context, Template
from django.test import RequestFactory, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.exceptions import DomainError, ImmutableRecordError
from apps.localization import selectors, services
from apps.localization.enums import TranslationOrigin, TranslationStatus
from apps.localization.models import Country, Currency, CurrencyRate, Language, LocalizationSettings, TranslationKey

pytestmark = pytest.mark.django_db


@pytest.fixture
def french():
    return Language.objects.create(code="fr", name="French", native_name="Français")


@pytest.fixture
def euro():
    return Currency.objects.create(code="EUR", name="Euro", symbol="€", symbol_position="AFTER")


@pytest.fixture
def client():
    return APIClient()


def _publish(key: str, language: Language, value: str) -> None:
    namespace, _, name = key.partition(".")
    row = services.save_translation(
        translation_key=TranslationKey.objects.get(namespace=namespace, key=name), language=language, value=value
    )
    services.publish_translation(translation=row)


def _resolve(**kwargs):
    request = RequestFactory().get(kwargs.pop("path", "/"), kwargs.pop("query", {}), **kwargs)
    return selectors.resolve(request)


# --- seeds -------------------------------------------------------------------------------------------------


def test_P1_T13_seeds_are_idempotent():
    seed = importlib.import_module("apps.localization.migrations.0002_seed_defaults").seed
    from django.apps import apps

    seed(apps, None)
    seed(apps, None)
    assert Language.objects.filter(code="en").count() == 1
    assert Currency.objects.filter(code="USD").count() == 1
    assert LocalizationSettings.objects.count() == 1
    assert Country.objects.count() == 249
    assert selectors.defaults() == ("en", "USD")


def test_P1_T13_registry_keys_are_synced_after_migrate():
    assert TranslationKey.objects.filter(namespace="errors", key="not_found").exists()
    assert TranslationKey.objects.get(namespace="money", key="approx").placeholders == ["amount"]


# --- translation fallback ------------------------------------------------------------------------------------


def test_P1_T13_missing_translation_falls_back_to_english_source(french):
    assert selectors.t("errors.not_found", language="fr") == "Not found."


def test_P1_T13_published_translation_wins_draft_does_not(french):
    key = TranslationKey.objects.get(namespace="errors", key="not_found")
    draft = services.save_translation(translation_key=key, language=french, value="Introuvable.")
    assert selectors.t("errors.not_found", language="fr") == "Not found."
    services.publish_translation(translation=draft)
    assert selectors.t("errors.not_found", language="fr") == "Introuvable."


def test_P1_T13_staff_can_override_the_english_text_too():
    _publish("errors.not_found", Language.objects.get(code="en"), "We could not find that.")
    assert selectors.t("errors.not_found", language="en") == "We could not find that."


def test_P1_T13_placeholder_mismatch_blocks_publish(french):
    key = TranslationKey.objects.get(namespace="money", key="approx")
    bad = services.save_translation(translation_key=key, language=french, value="environ {montant}")
    with pytest.raises(DomainError) as raised:
        services.publish_translation(translation=bad)
    assert raised.value.code == "VALIDATION_ERROR"


def test_P1_T13_translated_value_is_escaped_in_templates(french):
    _publish("locale.language", french, "<script>alert(1)</script>")
    request = RequestFactory().get("/", {"lang": "fr"})
    setattr(request, "locale", selectors.resolve(request))  # noqa: B010 - WSGIRequest has no declared attribute
    html = Template('{% load localization %}{% t "locale.language" %}').render(Context({"request": request}))
    assert "<script>" not in html
    assert "&lt;script&gt;" in html


def test_P1_T13_machine_translation_never_replaces_manual(french):
    key = TranslationKey.objects.get(namespace="locale", key="country")
    manual = services.save_translation(translation_key=key, language=french, value="Pays")
    kept = services.save_translation(
        translation_key=key, language=french, value="Nation", origin=TranslationOrigin.MACHINE
    )
    assert kept.pk == manual.pk
    assert kept.value == "Pays"


def test_P1_T13_changed_source_flags_translations_outdated(french, monkeypatch):
    _publish("locale.country", french, "Pays")
    monkeypatch.setattr(services, "declared_keys", lambda: {"locale.country": "Your country"})
    services.sync_translation_keys()
    row = TranslationKey.objects.get(namespace="locale", key="country").translations.get()
    assert row.is_outdated is True
    assert row.status == TranslationStatus.PUBLISHED


# --- request resolution --------------------------------------------------------------------------------------


def test_P1_T13_disabled_language_cookie_falls_back_to_default(french):
    services.set_enabled(obj=french, enabled=False)
    request = RequestFactory().get("/")
    request.COOKIES["ta_lang"] = "fr"
    assert selectors.resolve(request).language.code == "en"


def test_P1_T13_accept_language_matches_base_language(french):
    assert _resolve(HTTP_ACCEPT_LANGUAGE="fr-CA,fr;q=0.9,en;q=0.5").language.code == "fr"
    assert _resolve(HTTP_ACCEPT_LANGUAGE="de-DE").language.code == "en"


@override_settings(GEO_COUNTRY_HEADER_META="HTTP_CF_IPCOUNTRY")
def test_P1_T13_geo_country_sets_first_visit_currency_and_language(french, euro):
    Country.objects.filter(code="FR").update(default_currency=euro, default_language=french)
    locale = _resolve(HTTP_CF_IPCOUNTRY="FR")
    assert (locale.country.code, locale.currency.code, locale.language.code) == ("FR", "EUR", "fr")
    assert _resolve(HTTP_CF_IPCOUNTRY="ZZ").country is None


def test_P1_T13_invalid_api_locale_param_is_400(client):
    response = client.get("/api/v1/bootstrap", {"lang": "xx", "currency": "usd"})
    error = response.json()["error"]
    assert response.status_code == 400
    assert error["code"] == "VALIDATION_ERROR"
    assert set(error["fields"]) == {"lang"}


def test_P1_T13_api_error_messages_are_translated(client, french):
    _publish("errors.not_found", french, "Introuvable.")
    response = client.get("/api/v1/does-not-exist", {"lang": "fr"})
    assert response.json()["error"]["message"] == "Introuvable."
    assert response["Content-Language"] == "fr"


# --- defaults and currencies ---------------------------------------------------------------------------------


def test_P1_T13_default_language_and_currency_cannot_be_disabled():
    for obj in (Language.objects.get(code="en"), Currency.objects.get(code="USD")):
        with pytest.raises(DomainError):
            services.set_enabled(obj=obj, enabled=False)


def test_P1_T13_default_must_be_enabled(euro):
    services.set_enabled(obj=euro, enabled=False)
    with pytest.raises(DomainError):
        services.set_defaults(currency=euro)
    services.set_enabled(obj=euro, enabled=True)
    services.set_defaults(currency=euro)
    assert selectors.defaults() == ("en", "EUR")


def test_P1_T13_rates_are_positive_distinct_and_immutable(euro):
    usd = Currency.objects.get(code="USD")
    now = timezone.now()
    with pytest.raises(DomainError):
        services.add_rate(base=usd, quote=euro, rate=Decimal("0"), effective_at=now)
    with pytest.raises(DomainError):
        services.add_rate(base=usd, quote=usd, rate=Decimal("1"), effective_at=now)
    rate = services.add_rate(base=usd, quote=euro, rate=Decimal("0.9"), effective_at=now)
    with pytest.raises(ImmutableRecordError):
        rate.save()
    assert CurrencyRate.objects.count() == 1


def test_P1_T13_money_shows_original_and_estimate_only_with_fresh_rate(euro):
    usd = Currency.objects.get(code="USD")
    now = timezone.now()
    plain = services.format_money(amount=Decimal("129.99"), currency="USD", language="en", display_currency="EUR")
    assert (plain.original, plain.estimate) == ("$129.99", None)

    services.add_rate(base=usd, quote=euro, rate=Decimal("0.9"), effective_at=now - timedelta(hours=1))
    shown = services.format_money(amount=Decimal("129.99"), currency="USD", language="en", display_currency="EUR")
    assert shown.original == "$129.99"
    assert shown.estimate == "approx. 116.99 €"

    inverse = services.format_money(amount=Decimal("90"), currency="EUR", language="en", display_currency="USD")
    assert inverse.estimate == "approx. $100.00"

    services.add_rate(
        base=usd, quote=euro, rate=Decimal("0.5"), effective_at=now - timedelta(minutes=30), expires_at=now
    )
    later = services.format_money(amount=Decimal("10"), currency="USD", language="en", display_currency="EUR")
    assert later.estimate == "approx. 9.00 €"  # the expired newer rate is skipped


def test_P1_T13_money_respects_minor_units():
    Currency.objects.create(code="JPY", name="Yen", symbol="¥", minor_units=0)
    Currency.objects.create(code="KWD", name="Kuwaiti Dinar", symbol="KD", minor_units=3, symbol_position="AFTER")
    assert services.format_money(amount=Decimal("1234.5"), currency="JPY", language="en").original == "¥1,235"
    assert services.format_money(amount=Decimal("1.2345"), currency="KWD", language="en").original == "1.235 KD"


# --- bootstrap -------------------------------------------------------------------------------------------------


def test_P1_T13_bootstrap_lists_enabled_values_and_viewer(client, french):
    Language.objects.create(code="de", name="German", native_name="Deutsch", enabled=False)
    body = client.get("/api/v1/bootstrap", {"lang": "fr", "country": "PK"}).json()
    assert [lang["code"] for lang in body["languages"]] == ["en", "fr"]
    assert [c["code"] for c in body["currencies"]] == ["USD"]
    assert len(body["countries"]) == 249
    assert body["default_language"] == "en"
    assert body["viewer"] == {"language": "fr", "currency": "USD", "country": "PK"}
