"""What machine translation can translate (F11, ADR-026). Owner apps register their models in `AppConfig.ready`, so
localization never imports them (import-linter). UI strings (TranslationKey → Translation) register here too."""

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from typing import Any

from django.db.models import Model, Q


@dataclass(frozen=True)
class Translatable:
    owner_type: str  # "ui", "page", "email" …; also the console label key `control.mt.type.<owner_type>`
    owner_model: type[Model]
    row_model: type[Model]  # a TranslationRow-shaped model
    owner_field: str  # the row's FK to the owner
    fields: dict[str, str]  # owner attribute → row attribute
    ident: Callable[[Any], str]  # stable public identifier (task payload, console)
    lookup: Callable[[list[str]], Q]  # owners for a list of identifiers
    auto_publish: Callable[[Any], bool] = field(default=lambda owner: True)  # False = always staff-reviewed
    # Language of the owner's own text (imported products: their source's content language); None = default.
    source_language: Callable[[Any], str | None] = field(default=lambda owner: None)
    on_change: Callable[[Any], None] = field(default=lambda owner: None)  # e.g. rebuild a search vector


_REGISTRY: dict[str, Translatable] = {}


def register(entry: Translatable) -> None:
    _REGISTRY[entry.owner_type] = entry


def get(owner_type: str) -> Translatable:
    return _REGISTRY[owner_type]


def entries() -> Iterable[Translatable]:
    return list(_REGISTRY.values())
