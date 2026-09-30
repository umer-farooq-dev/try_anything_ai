from django.conf import settings
from django.urls import URLResolver
from django.urls.resolvers import LocalePrefixPattern
from django.utils.translation import get_language

from . import selectors


class DatabaseLocalePrefixPattern(LocalePrefixPattern):
    """Like Django's i18n_patterns prefix, but the unprefixed language is the DB default (ADR-025/026)."""

    def __init__(self):
        super().__init__(prefix_default_language=False)

    @property
    def language_prefix(self):
        default_language = selectors.defaults()[0]
        language = get_language() or default_language
        return "" if language == default_language else f"{language}/"


def localized_patterns(*urls):
    """Website URLs: default language unprefixed, every other enabled language under `/<code>/`."""
    return [URLResolver(DatabaseLocalePrefixPattern(), list(urls))]


def localized_path(path: str, language: str) -> str:
    """Swap the language prefix of a website path (the default language has none)."""
    parts = path.split("/")
    if len(parts) > 1 and parts[1] in dict(settings.LANGUAGES):
        path = "/" + "/".join(parts[2:])
    return path if language == selectors.defaults()[0] else f"/{language}{path}"
