from django.db import migrations, models



def default_garment_fit():
    return {"width": 1.05, "length": 1.10, "neck": 0.20, "opacity": 1.0,
            "tolerance": 40, "visibility": 0.50, "layer_max_px": 900}


class Migration(migrations.Migration):
    dependencies = [("tryon", "0005_tryonjob_vtonsettings_vtonupload_tryonresult_and_more")]
    operations = [migrations.AddField(model_name="livesettings", name="garment_fit",
                                       field=models.JSONField(default=default_garment_fit))]
