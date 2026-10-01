from django.conf import settings

from apps.core import crypto

from ..enums import MachineTranslator
from .base import FakeTranslationProvider, ProviderError, TranslationProvider
from .deepl import DeepLProvider
from .google import GoogleProvider

__all__ = ["ProviderError", "TranslationProvider", "build", "fake_allowed"]


def fake_allowed() -> bool:
    return bool(getattr(settings, "LOCALIZATION_FAKE_TRANSLATOR", False))


def build(provider: str, api_key_encrypted: str = "", api_key: str = "") -> TranslationProvider:
    """The provider chosen in the console; `api_key` (plain) wins over the stored encrypted one."""
    if provider == MachineTranslator.FAKE:
        if not fake_allowed():
            raise ProviderError("rejected")
        return FakeTranslationProvider()
    key = api_key or (crypto.decrypt(api_key_encrypted) if api_key_encrypted else "")
    if not key:
        raise ProviderError("auth_failed")
    return DeepLProvider(key) if provider == MachineTranslator.DEEPL else GoogleProvider(key)
