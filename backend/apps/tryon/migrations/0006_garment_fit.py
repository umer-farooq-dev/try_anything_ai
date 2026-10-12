from django.db import migrations, models

from apps.tryon.models import default_garment_fit


class Migration(migrations.Migration):
    dependencies = [("tryon", "0005_tryonjob_vtonsettings_vtonupload_tryonresult_and_more")]
    operations = [migrations.AddField(model_name="livesettings", name="garment_fit",
                                       field=models.JSONField(default=default_garment_fit))]
