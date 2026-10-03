from django.db import models


class PartnerStatus(models.TextChoices):
    PROSPECT = "PROSPECT"
    NEGOTIATING = "NEGOTIATING"
    ACTIVE = "ACTIVE"
    PAUSED = "PAUSED"
    ENDED = "ENDED"
