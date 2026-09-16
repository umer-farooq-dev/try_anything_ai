import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("configuration", "0006_backfill_translation_keys")]
    operations = [
        migrations.AlterField(
            model_name="translation",
            name="translation_key",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="translations",
                to="configuration.translationkey",
            ),
        ),
    ]
