from .base import TranslationProvider, post_json

_TARGETS = {"zh-hans": "zh-CN", "zh-hant": "zh-TW"}


def _code(language: str) -> str:
    if language in _TARGETS:
        return _TARGETS[language]
    base, _, region = language.partition("-")
    return f"{base}-{region.upper()}" if region else base


class GoogleProvider(TranslationProvider):
    """Cloud Translation basic (v2) with an API key."""

    def __init__(self, api_key: str):
        self.api_key = api_key

    def _translate(self, texts, source_lang, target_lang):
        payload = {"q": texts, "source": source_lang.split("-")[0], "target": _code(target_lang), "format": "html"}
        data = post_json(
            "https://translation.googleapis.com/language/translate/v2", payload=payload, params={"key": self.api_key}
        )
        return [item["translatedText"] for item in data["data"]["translations"]]
