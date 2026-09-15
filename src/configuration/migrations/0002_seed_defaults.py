from django.db import migrations


def seed(apps, schema_editor):
    alias = schema_editor.connection.alias
    language, _ = apps.get_model("configuration", "Language").objects.using(alias).get_or_create(
        code="en", defaults={"name": "English", "native_name": "English"},
    )
    currency, _ = apps.get_model("configuration", "Currency").objects.using(alias).get_or_create(
        code="USD", defaults={"name": "US dollar", "symbol": "$"},
    )
    apps.get_model("configuration", "SiteConfiguration").objects.using(alias).get_or_create(
        pk=1, defaults={"default_language": language, "default_currency": currency},
    )


class Migration(migrations.Migration):
    dependencies = [("configuration", "0001_initial")]
    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
