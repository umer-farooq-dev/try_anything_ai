from django.db import models


class Direction(models.TextChoices):
    LTR = "LTR"
    RTL = "RTL"


class SymbolPosition(models.TextChoices):
    BEFORE = "BEFORE"
    AFTER = "AFTER"


class TranslationStatus(models.TextChoices):
    DRAFT = "DRAFT"
    PUBLISHED = "PUBLISHED"


class TranslationOrigin(models.TextChoices):
    MANUAL = "MANUAL"
    MACHINE = "MACHINE"


class MachineTranslator(models.TextChoices):
    """OQ-11: staff pick the provider in System settings → Machine translation (ADR-031)."""

    DEEPL = "DEEPL"
    GOOGLE = "GOOGLE"
    FAKE = "FAKE"  # local/dev only (settings.LOCALIZATION_FAKE_TRANSLATOR); prefixes text with [lang]
