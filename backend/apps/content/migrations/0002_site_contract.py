# Generated for F1/UI1 site identity, navigation and page-layout contract.

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("content", "0001_initial")]

    operations = [
        migrations.CreateModel(
            name="SiteIdentity",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("site_name", models.CharField(default="TryAnything AI", max_length=120)),
                ("tagline", models.CharField(blank=True, max_length=240)),
                ("logo_url", models.URLField(blank=True, max_length=2000)),
                ("favicon_url", models.URLField(blank=True, max_length=2000)),
                ("theme_key", models.CharField(default="editorial-tech-luxe", max_length=80)),
                ("content_version", models.PositiveIntegerField(default=1)),
            ],
            options={"constraints": [models.CheckConstraint(condition=models.Q(id=1), name="site_identity_singleton")]},
        ),
        migrations.CreateModel(
            name="NavigationMenu",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("location", models.CharField(max_length=40)),
                ("version", models.PositiveIntegerField(default=1)),
                ("status", models.CharField(choices=[("DRAFT", "Draft"), ("PUBLISHED", "Published")], default="DRAFT", max_length=9)),
                ("items", models.JSONField(blank=True, default=list)),
                ("content_version", models.PositiveIntegerField(default=1)),
            ],
            options={
                "ordering": ["location", "-version"],
                "constraints": [models.UniqueConstraint(fields=("location", "version"), name="navigation_location_version_unique")],
            },
        ),
        migrations.CreateModel(
            name="PageLayout",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("created_at", models.DateTimeField(auto_now_add=True, db_index=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("slug", models.SlugField(max_length=80)),
                ("version", models.PositiveIntegerField(default=1)),
                ("status", models.CharField(choices=[("DRAFT", "Draft"), ("PUBLISHED", "Published")], default="DRAFT", max_length=9)),
                ("sections", models.JSONField(blank=True, default=list)),
                ("content_version", models.PositiveIntegerField(default=1)),
            ],
            options={
                "ordering": ["slug", "-version"],
                "constraints": [models.UniqueConstraint(fields=("slug", "version"), name="page_layout_slug_version_unique")],
            },
        ),
    ]
