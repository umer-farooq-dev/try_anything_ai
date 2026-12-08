"""Admin-edited pages and emails (docs/04 §14, ADR-026): no page or email text lives in template files."""

from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.models import BaseModel
from apps.localization.enums import TranslationStatus
from apps.localization.models import TranslationRow

from .enums import PageKind


class ContentPage(BaseModel):
    slug = models.SlugField(max_length=80, unique=True)  # /<lang>/pages/<slug>/; legal: terms, privacy, …
    kind = models.CharField(max_length=5, choices=PageKind.choices, default=PageKind.INFO)
    title = models.CharField(max_length=160)  # source text in the default language
    body = models.TextField()  # markdown, rendered safely
    policy_version = models.CharField(max_length=20, blank=True)  # LEGAL only; ConsentRecord.policy_version
    status = models.CharField(max_length=9, choices=TranslationStatus.choices, default=TranslationStatus.DRAFT)

    class Meta:
        ordering = ["slug"]
        permissions = [("manage_legal_pages", "Can create, edit and publish LEGAL pages")]

    def __str__(self):
        return self.slug


class ContentPageTranslation(TranslationRow):
    page = models.ForeignKey(ContentPage, on_delete=models.CASCADE, related_name="translations")
    title = models.CharField(max_length=160)
    body = models.TextField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["page", "language"], name="content_page_translation_unique")]

    def __str__(self):
        return f"{self.page_id}:{self.language_id}"


class EmailTemplate(BaseModel):
    """The code sends by `key` only; keys and placeholders are declared in content/emails.py and seeded."""

    key = models.CharField(max_length=80, unique=True)  # e.g. account.verify_email
    subject = models.CharField(max_length=200)
    body = models.TextField()  # markdown with {placeholders}
    placeholders = ArrayField(models.CharField(max_length=40), default=list, blank=True)

    class Meta:
        ordering = ["key"]

    def __str__(self):
        return self.key


class EmailTemplateTranslation(TranslationRow):
    template = models.ForeignKey(EmailTemplate, on_delete=models.CASCADE, related_name="translations")
    subject = models.CharField(max_length=200)
    body = models.TextField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["template", "language"], name="content_email_translation_unique")
        ]

    def __str__(self):
        return f"{self.template_id}:{self.language_id}"


class SiteIdentity(BaseModel):
    """Published public identity; singleton edited through the control console (F1/UI1)."""

    site_name = models.CharField(max_length=120, default="TryAnything AI")
    tagline = models.CharField(max_length=240, blank=True)
    logo_url = models.URLField(max_length=2000, blank=True)
    favicon_url = models.URLField(max_length=2000, blank=True)
    theme_key = models.CharField(max_length=80, default="editorial-tech-luxe")
    content_version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.CheckConstraint(condition=models.Q(id=1), name="site_identity_singleton")]


class NavigationMenu(BaseModel):
    """Versioned menu payload; JSON keeps the public contract additive for web and Flutter."""

    location = models.CharField(max_length=40)
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=9, choices=TranslationStatus.choices, default=TranslationStatus.DRAFT)
    items = models.JSONField(default=list, blank=True)
    content_version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["location", "version"], name="navigation_location_version_unique")
        ]
        ordering = ["location", "-version"]


class PageLayout(BaseModel):
    """Published page section layout controlled by staff, never hardcoded in the client."""

    slug = models.SlugField(max_length=80)
    version = models.PositiveIntegerField(default=1)
    status = models.CharField(max_length=9, choices=TranslationStatus.choices, default=TranslationStatus.DRAFT)
    sections = models.JSONField(default=list, blank=True)
    content_version = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["slug", "version"], name="page_layout_slug_version_unique")]
        ordering = ["slug", "-version"]
