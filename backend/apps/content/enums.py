from django.db import models


class PageKind(models.TextChoices):
    LEGAL = "LEGAL"  # versioned for consent; Super Admin + re-auth (docs/09 §3)
    INFO = "INFO"
