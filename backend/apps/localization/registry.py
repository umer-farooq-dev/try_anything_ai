"""UI string registry: each app may declare `<app>/translation_keys.py` with `KEYS = {"ns.key": "English source"}`.

The English source is the developer default; staff override every language (English included) in the control
console. `sync_translation_keys` (run after migrate) mirrors the registry into TranslationKey rows.
"""

import importlib
from string import Formatter

from django.apps import apps
from django.utils.module_loading import module_has_submodule


def placeholders(text: str) -> list[str]:
    return sorted({name for _, name, _, _ in Formatter().parse(text) if name is not None and name != ""})


def declared_keys() -> dict[str, str]:
    keys: dict[str, str] = {}
    for config in apps.get_app_configs():
        if module_has_submodule(config.module, "translation_keys"):
            keys.update(importlib.import_module(f"{config.name}.translation_keys").KEYS)
    return keys
