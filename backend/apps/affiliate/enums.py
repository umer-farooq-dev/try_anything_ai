from django.db import models


class PageContext(models.TextChoices):
    PDP = "PDP"
    LOOK = "LOOK"
    COMPARE = "COMPARE"
    TRYON_RESULT = "TRYON_RESULT"
