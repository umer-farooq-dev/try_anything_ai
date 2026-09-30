"""Seed the feature flags named in docs/13 §8 — all OFF. Staff turn them on in the control console."""

from django.db import migrations

SWITCHES = (
    "auto_translate",
    "vton_enabled",
    "vton_guest_demo",
    "asset_factory_enabled",
    "recommendations_enabled",
    "guest_captcha",
    "partner_reports",
    "maintenance_mode",
)
FLAGS = ("live_tryon_watch", "live_tryon_earrings")


def seed(apps, schema_editor):
    Switch = apps.get_model("waffle", "Switch")
    Flag = apps.get_model("waffle", "Flag")
    for name in SWITCHES:
        Switch.objects.get_or_create(name=name, defaults={"active": False})
    for name in FLAGS:
        Flag.objects.get_or_create(name=name, defaults={"everyone": False})


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0001_initial"),
        ("waffle", "0004_update_everyone_nullbooleanfield"),
    ]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
