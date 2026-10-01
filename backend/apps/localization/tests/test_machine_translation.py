import pytest
import requests
from waffle.models import Switch

from apps.core.exceptions import DomainError, RetryableError
from apps.localization import providers, selectors, services
from apps.localization.models import Language, LocalizationSettings, Translation, TranslationKey
from apps.localization.providers.base import FakeTranslationProvider, ProviderError, protect, restore
from apps.localization.providers.deepl import DeepLProvider
from apps.localization.providers.google import GoogleProvider

pytestmark = pytest.mark.django_db
KEY = "control.mt.missing_count"  # "{count} not translated"


@pytest.fixture
def french():
    language = Language.objects.create(code="fr", name="French", native_name="Français")
    services.invalidate_cache()
    return language


@pytest.fixture
def fake_on():
    services.save_machine_translation_config(provider="FAKE", api_key="", enabled=True, auto_publish=False, actor=None)


def _key() -> TranslationKey:
    namespace, _, key = KEY.partition(".")
    return TranslationKey.objects.get(namespace=namespace, key=key)


def test_P2_T16_placeholders_links_and_lines_survive_the_provider_markup():
    text = "Hi {name} & <b>\n\n[Open]({link}) or [docs](https://example.com/a?b=1&c=2)"
    assert restore(protect(text)) == text
    assert '<span translate="no">{name}</span>' in protect(text)
    out = FakeTranslationProvider().translate(texts=[text], source_lang="en", target_lang="fr")
    assert out == [f"[fr] {text}"]


def test_P2_T16_machine_rows_are_drafts_and_idempotent(french, fake_on):
    assert services.translate_content(owner_type="ui", idents=[KEY], languages=["fr"]) == 1
    row = Translation.objects.get(translation_key=_key(), language=french)
    assert (row.origin, row.status, row.value) == ("MACHINE", "DRAFT", "[fr] {count} not translated")
    assert selectors.t(KEY, language="fr", count=3) == "3 not translated"  # auto_publish_machine=false: not served
    assert services.translate_content(owner_type="ui", idents=[KEY], languages=["fr"]) == 0  # up to date


def test_P2_T16_auto_publish_serves_machine_text(french, fake_on):
    LocalizationSettings.objects.filter(id=1).update(auto_publish_machine=True)
    services.translate_content(owner_type="ui", idents=[KEY], languages=["fr"])
    assert selectors.t(KEY, language="fr", count=3) == "[fr] 3 not translated"


def test_P2_T16_manual_rows_are_kept_and_flagged_outdated(french, fake_on):
    key = _key()
    services.save_translation(translation_key=key, language=french, value="{count} non traduits")
    key.source_text = "{count} untranslated"
    key.save()
    assert services.translate_content(owner_type="ui", idents=[KEY], languages=["fr"]) == 0
    row = Translation.objects.get(translation_key=key, language=french)
    assert (row.origin, row.value, row.is_outdated) == ("MANUAL", "{count} non traduits", True)


def test_P2_T16_nothing_happens_while_switched_off(french):
    assert services.translate_content(owner_type="ui", idents=[KEY], languages=["fr"]) == 0
    assert not Translation.objects.filter(language=french).exists()


def test_P2_T16_settings_need_a_working_key_and_never_store_it_plain(monkeypatch, settings):
    with pytest.raises(DomainError) as missing:
        services.save_machine_translation_config(
            provider="DEEPL", api_key="", enabled=True, auto_publish=False, actor=None
        )
    assert missing.value.fields == {"api_key": ["required"]}

    def refuse(*args, **kwargs):
        raise ProviderError("auth_failed")

    monkeypatch.setattr(DeepLProvider, "_translate", refuse)
    with pytest.raises(DomainError) as refused:
        services.save_machine_translation_config(
            provider="DEEPL", api_key="bad-key", enabled=True, auto_publish=False, actor=None
        )
    assert refused.value.fields == {"api_key": ["auth_failed"]}

    monkeypatch.setattr(DeepLProvider, "_translate", lambda self, texts, s, t: ["Hallo"])
    config = services.save_machine_translation_config(
        provider="DEEPL", api_key="good-key:fx", enabled=True, auto_publish=True, actor=None
    )
    assert "good-key" not in config.api_key_encrypted and config.has_key
    assert Switch.objects.get(name="auto_translate").active
    settings.LOCALIZATION_FAKE_TRANSLATOR = False
    with pytest.raises(DomainError):
        services.save_machine_translation_config(
            provider="FAKE", api_key="", enabled=True, auto_publish=False, actor=None
        )


class _Response:
    def __init__(self, status, data=None):
        self.status_code, self._data = status, data

    def json(self):
        return self._data


def test_P2_T16_deepl_and_google_requests(monkeypatch):
    calls = []

    def post(url, **kwargs):
        calls.append((url, kwargs))
        if "deepl" in url:
            return _Response(
                200, {"translations": [{"text": t.replace("Hello", "Hallo")} for t in kwargs["json"]["text"]]}
            )
        return _Response(200, {"data": {"translations": [{"translatedText": "Bonjour"} for _ in kwargs["json"]["q"]]}})

    monkeypatch.setattr(requests, "post", post)
    assert DeepLProvider("k:fx").translate(texts=["Hello {name}"], source_lang="en", target_lang="pt") == [
        "Hallo {name}"
    ]
    url, kwargs = calls[-1]
    assert url == "https://api-free.deepl.com/v2/translate"
    assert kwargs["json"]["target_lang"] == "PT-PT" and kwargs["headers"]["Authorization"] == "DeepL-Auth-Key k:fx"
    assert GoogleProvider("g").translate(texts=["Hello"], source_lang="en", target_lang="zh-hans") == ["Bonjour"]
    url, kwargs = calls[-1]
    assert kwargs["json"]["target"] == "zh-CN" and kwargs["params"] == {"key": "g"}

    monkeypatch.setattr(requests, "post", lambda url, **kw: _Response(403))
    with pytest.raises(ProviderError):
        GoogleProvider("g").translate(texts=["x"], source_lang="en", target_lang="fr")
    monkeypatch.setattr(requests, "post", lambda url, **kw: _Response(503))
    with pytest.raises(RetryableError):
        DeepLProvider("k").translate(texts=["x"], source_lang="en", target_lang="fr")


def test_P2_T16_a_failed_run_is_shown_in_the_console(french, fake_on, monkeypatch):
    def refuse(*args, **kwargs):
        raise ProviderError("quota_exceeded")

    monkeypatch.setattr(FakeTranslationProvider, "_translate", refuse)
    services.translate_content(owner_type="ui", idents=[KEY], languages=["fr"])
    assert selectors.machine_translation_settings()["config"].last_error == "quota_exceeded"
    assert providers.fake_allowed()
