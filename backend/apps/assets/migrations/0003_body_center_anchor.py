from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("assets", "0002_live_2d_sprites")]
    operations = [migrations.AlterField(
        model_name="kindprofile", name="anchor",
        field=models.CharField(choices=[("NOSE_BRIDGE", "Nose bridge"), ("WRIST_CENTER", "Wrist center"),
                                        ("EARLOBE_LEFT", "Earlobe left"), ("EARLOBE_RIGHT", "Earlobe right"),
                                        ("NECK_BASE", "Neck base"), ("FINGER", "Finger"),
                                        ("BODY_CENTER", "Body center"), ("NONE", "None")], default="NONE", max_length=13),
    )]
