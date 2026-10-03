from django.db import models


class ReasonCode(models.TextChoices):
    """docs/phases/phase-10 P10-T03: why a product is recommended (localized as engagement.reason.<code>)."""

    SAVED_SIMILAR_COLOR = "SAVED_SIMILAR_COLOR"
    IN_BUDGET = "IN_BUDGET"
    SIZE_AVAILABLE = "SIZE_AVAILABLE"
    NEW_ARRIVAL = "NEW_ARRIVAL"
    POPULAR_IN_CATEGORY = "POPULAR_IN_CATEGORY"
    COMPLETES_LOOK = "COMPLETES_LOOK"


class Occasion(models.TextChoices):
    CASUAL = "CASUAL"
    OFFICE = "OFFICE"
    WEDDING = "WEDDING"
    PARTY = "PARTY"
    EID = "EID"
    SPORT = "SPORT"
    TRAVEL = "TRAVEL"


class RecommendationContext(models.TextChoices):
    HOME = "home"
    PDP = "pdp"


SIZE_KEYS = ("top", "bottom", "shoe", "ring")  # docs/04 §10 StyleProfile.sizes
