"""Every translation key written literally in a template or a console/website view is declared in some
`<app>/translation_keys.py`, so no page ever shows a raw key name (founder rule: nothing hardcoded)."""

import re
from pathlib import Path

import pytest

from apps.localization.registry import declared_keys

BACKEND = Path(__file__).resolve().parents[3]
TEMPLATE_KEY = re.compile(r"""\{%\s*t\s+['"]([a-z0-9_.A-Z]+)['"]""")
CODE_KEY = re.compile(r"""['"]((?:control|site|consent|catalog|money|errors?)\.[a-z0-9_]+\.[a-z0-9_.A-Z]+)['"]""")


def _literal_keys() -> dict[str, str]:
    found: dict[str, str] = {}
    for path in (BACKEND / "templates").rglob("*.html"):
        for key in TEMPLATE_KEY.findall(path.read_text(encoding="utf-8")):
            found.setdefault(key, str(path.relative_to(BACKEND)))
    for folder in ("apps/control", "apps/website"):
        for path in (BACKEND / folder).rglob("*.py"):
            if "tests" in path.parts or path.name == "translation_keys.py":
                continue
            for key in CODE_KEY.findall(path.read_text(encoding="utf-8")):
                if not key.endswith("."):  # a prefix that is completed at runtime
                    found.setdefault(key, str(path.relative_to(BACKEND)))
    return found


def test_every_literal_translation_key_is_declared():
    declared = declared_keys()
    used = _literal_keys()
    assert len(used) > 100  # the scan itself works
    missing = {key: where for key, where in used.items() if key not in declared}
    assert missing == {}


@pytest.mark.django_db
def test_a_key_newer_than_the_last_sync_shows_its_english_text_not_its_name():
    from apps.localization import selectors, services
    from apps.localization.models import TranslationKey

    TranslationKey.objects.filter(namespace="control", key="nav.catalog").delete()  # as if `migrate` had not run
    services.invalidate_cache()
    assert selectors.t("control.nav.catalog", language="en") == "Catalog"
