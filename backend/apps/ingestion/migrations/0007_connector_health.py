from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ingestion", "0006_import_snapshot")]

    operations = [
        migrations.AddField(
            model_name="merchantsource",
            name="connector_version",
            field=models.CharField(blank=True, default="1", max_length=40),
        ),
        migrations.AddField(
            model_name="merchantsource",
            name="last_health_detail",
            field=models.CharField(blank=True, max_length=240),
        ),
        migrations.AddField(
            model_name="merchantsource",
            name="last_health_status",
            field=models.CharField(blank=True, default="UNKNOWN", max_length=12),
        ),
        migrations.AddField(
            model_name="merchantsource",
            name="last_verified_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
    ]
