from django.db import models


class ActorType(models.TextChoices):
    USER = "USER"
    STAFF = "STAFF"
    SYSTEM = "SYSTEM"
    PROVIDER = "PROVIDER"


class SubjectType(models.TextChoices):
    USER = "USER"
    GUEST = "GUEST"
