from .base import TranslationProvider, post_json

# DeepL needs a regional variant for these targets; other codes are sent upper-cased (pt-br → PT-BR).
_TARGETS = {"en": "EN-US", "pt": "PT-PT"}


class DeepLProvider(TranslationProvider):
    def __init__(self, api_key: str):
        self.api_key = api_key

    def _translate(self, texts, source_lang, target_lang):
        host = "api-free.deepl.com" if self.api_key.endswith(":fx") else "api.deepl.com"  # free-plan keys end ":fx"
        payload = {
            "text": texts,
            "source_lang": source_lang.split("-")[0].upper(),
            "target_lang": _TARGETS.get(target_lang, target_lang.upper()),
            "tag_handling": "html",
        }
        data = post_json(
            f"https://{host}/v2/translate", payload=payload, headers={"Authorization": f"DeepL-Auth-Key {self.api_key}"}
        )
        return [item["text"] for item in data["translations"]]
