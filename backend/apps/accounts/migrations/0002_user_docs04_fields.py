# P2-T01: docs/04 §2 User fields; email login (case-insensitive unique), BaseModel timestamps.

import django.db.models.functions.text
import django.utils.timezone
from django.db import migrations, models

import apps.accounts.models


class Migration(migrations.Migration):
    dependencies = [
        ("accounts", "0001_initial"),
    ]

    operations = [
        migrations.AlterModelManagers(name="user", managers=[("objects", apps.accounts.models.UserManager())]),
        migrations.RemoveField(model_name="user", name="username"),
        migrations.RemoveField(model_name="user", name="first_name"),
        migrations.RemoveField(model_name="user", name="last_name"),
        migrations.RemoveField(model_name="user", name="date_joined"),
        migrations.AddField(
            model_name="user",
            name="created_at",
            field=models.DateTimeField(auto_now_add=True, db_index=True, default=django.utils.timezone.now),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="user",
            name="updated_at",
            field=models.DateTimeField(auto_now=True),
        ),
        migrations.AlterField(model_name="user", name="email", field=models.EmailField(max_length=254)),
        migrations.AlterField(model_name="user", name="is_staff", field=models.BooleanField(default=False)),
        migrations.AlterField(model_name="user", name="is_active", field=models.BooleanField(default=True)),
        migrations.AddField(
            model_name="user",
            name="status",
            field=models.CharField(
                choices=[
                    ("ACTIVE", "Active"),
                    ("SUSPENDED", "Suspended"),
                    ("DELETION_PENDING", "Deletion Pending"),
                    ("DELETED", "Deleted"),
                ],
                default="ACTIVE",
                max_length=20,
            ),
        ),
        migrations.AddField(model_name="user", name="email_verified_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddField(model_name="user", name="display_name", field=models.CharField(blank=True, max_length=80)),
        migrations.AddField(model_name="user", name="locale", field=models.CharField(blank=True, max_length=35)),
        migrations.AddField(model_name="user", name="timezone", field=models.CharField(default="UTC", max_length=50)),
        migrations.AddField(model_name="user", name="display_currency", field=models.CharField(blank=True, max_length=3)),
        migrations.AddField(model_name="user", name="country", field=models.CharField(blank=True, max_length=2)),
        migrations.AddField(model_name="user", name="deleted_at", field=models.DateTimeField(blank=True, null=True)),
        migrations.AddConstraint(
            model_name="user",
            constraint=models.UniqueConstraint(
                django.db.models.functions.text.Lower("email"), name="accounts_user_email_ci_unique"
            ),
        ),
    ]
