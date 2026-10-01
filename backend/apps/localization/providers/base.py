"""Machine translation (ADR-026, OQ-11). Providers translate HTML so `{placeholders}`, markdown link targets and
line breaks survive: they are wrapped in `translate="no"` spans / `<br>`, which DeepL and Google both honour."""

import html
import re
from abc import ABC, abstractmethod

import requests

from apps.core.exceptions import RetryableError

_KEEP = re.compile(r"\{[^{}\s]+\}|\]\([^)\s]+\)")  # {name} placeholders and markdown "](url)" targets
_SPAN = re.compile(r"<span[^>]*>(.*?)</span>", re.S)
_BR = re.compile(r"[ \t]*<br\s*/?>[ \t]*")


class ProviderError(Exception):
    """A non-retryable refusal; `code` is shown in the console: auth_failed, quota_exceeded, rejected."""

    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


def protect(text: str) -> str:
    escaped = html.escape(text, quote=False)
    return _KEEP.sub(lambda m: f'<span translate="no">{m.group(0)}</span>', escaped).replace("\n", "<br>")


def restore(text: str) -> str:
    return html.unescape(_BR.sub("\n", _SPAN.sub(r"\1", text)))


def post_json(url: str, *, payload: dict, headers: dict | None = None, params: dict | None = None) -> dict:
    try:
        response = requests.post(url, json=payload, headers=headers, params=params, timeout=30)
    except requests.RequestException as exc:
        raise RetryableError("translation provider unreachable") from exc
    if response.status_code in (401, 403):
        raise ProviderError("auth_failed")
    if response.status_code == 456:  # DeepL: character quota used up
        raise ProviderError("quota_exceeded")
    if response.status_code == 429 or response.status_code >= 500:
        raise RetryableError(f"translation provider answered {response.status_code}")
    if response.status_code >= 400:
        raise ProviderError("rejected")  # e.g. a language the provider does not support
    try:
        return response.json()
    except ValueError as exc:
        raise RetryableError("translation provider sent invalid JSON") from exc


class TranslationProvider(ABC):
    batch_size = 50

    def translate(self, *, texts: list[str], source_lang: str, target_lang: str) -> list[str]:
        """Translate `texts` (same order). Raises ProviderError (stop) or RetryableError (task retries)."""
        out: list[str] = []
        for start in range(0, len(texts), self.batch_size):
            chunk = [protect(text) for text in texts[start : start + self.batch_size]]
            out += [restore(text) for text in self._translate(chunk, source_lang, target_lang)]
        return out

    @abstractmethod
    def _translate(self, texts: list[str], source_lang: str, target_lang: str) -> list[str]: ...


class FakeTranslationProvider(TranslationProvider):
    """Tests and local development: no network, keeps every placeholder."""

    def _translate(self, texts, source_lang, target_lang):
        return [f"[{target_lang}] {text}" for text in texts]
