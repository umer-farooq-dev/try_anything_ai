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
