"""Seed English, USD, the settings singleton and the ISO 3166 country list (ADR-025/027). Idempotent."""

import json
from pathlib import Path

from django.db import migrations

COUNTRIES = Path(__file__).resolve().parent.parent / "data" / "iso3166.json"


def seed(apps, schema_editor):
    Language = apps.get_model("localization", "Language")
    Currency = apps.get_model("localization", "Currency")
    Country = apps.get_model("localization", "Country")
    Settings = apps.get_model("localization", "LocalizationSettings")

    english, _ = Language.objects.get_or_create(
        code="en", defaults={"name": "English", "native_name": "English", "direction": "LTR"}
    )
    usd, _ = Currency.objects.get_or_create(
        code="USD", defaults={"name": "US Dollar", "symbol": "$", "minor_units": 2, "symbol_position": "BEFORE"}
    )
    Settings.objects.get_or_create(id=1, defaults={"default_language": english, "default_currency": usd})
    for row in json.loads(COUNTRIES.read_text(encoding="utf-8")):
        Country.objects.get_or_create(code=row["code"], defaults={"name": row["name"]})


class Migration(migrations.Migration):
    dependencies = [("localization", "0001_initial")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
