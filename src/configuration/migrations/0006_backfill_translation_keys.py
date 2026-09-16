from django.db import migrations


def forwards(apps, schema_editor):
    Translation = apps.get_model("configuration", "Translation")
    TranslationKey = apps.get_model("configuration", "TranslationKey")
    for translation in Translation.objects.filter(translation_key__isnull=True).iterator():
        raw_key = translation.key
        if "." in raw_key:
            namespace, short_key = raw_key.split(".", 1)
        else:
            namespace, short_key = "general", raw_key
        registry, _ = TranslationKey.objects.get_or_create(
            namespace=namespace,
            key=short_key,
            defaults={"source_text": translation.value if translation.language.code == "en" else raw_key},
        )
        translation.translation_key_id = registry.pk
        translation.save(update_fields=["translation_key"])


class Migration(migrations.Migration):
    dependencies = [("configuration", "0005_currencyrate_expires_at_currencyrate_source_and_more")]
    operations = [migrations.RunPython(forwards, migrations.RunPython.noop)]
