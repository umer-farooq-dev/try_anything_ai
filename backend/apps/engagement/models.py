"""docs/04 §10: favorites, saved looks and the style profile. Favorites and looks belong to a subject (user or
guest), so the guest → user merge is one UPDATE per table."""

from decimal import Decimal

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.db import models

from apps.core.enums import SubjectType
from apps.core.models import BaseModel, PublicIdMixin

NEUTRAL_COLORS = ["BLACK", "WHITE", "GREY", "BEIGE", "BROWN", "GOLD", "SILVER"]


def default_neutral_colors() -> list[str]:
    return list(NEUTRAL_COLORS)


class Favorite(BaseModel):
    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    variant = models.ForeignKey("catalog.Variant", null=True, blank=True, on_delete=models.CASCADE, related_name="+")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["subject_type", "subject_id", "product", "variant"],
                                    nulls_distinct=False, name="favorite_unique"),
        ]  # fmt: skip
        indexes = [models.Index(fields=["subject_type", "subject_id"])]


class SavedLook(PublicIdMixin, BaseModel):
    """A shopper's look, or an editorial look (P10-T04) curated by staff in the console and used for COMPLETES_LOOK."""

    PUBLIC_ID_PREFIX = "lok"

    subject_type = models.CharField(max_length=5, choices=SubjectType.choices)
    subject_id = models.BigIntegerField()
    title = models.CharField(max_length=80)
    is_editorial = models.BooleanField(default=False)

    class Meta:
        indexes = [models.Index(fields=["subject_type", "subject_id"])]

    def __str__(self):
        return self.title


class SavedLookItem(models.Model):
    look = models.ForeignKey(SavedLook, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", on_delete=models.CASCADE, related_name="+")
    variant = models.ForeignKey("catalog.Variant", null=True, blank=True, on_delete=models.CASCADE, related_name="+")
    position = models.SmallIntegerField(default=0)

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.look_id}:{self.position}"


class StyleProfile(BaseModel):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    sizes = models.JSONField(default=dict, blank=True)  # {top, bottom, shoe, ring}
    budget_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    budget_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    currency = models.CharField(max_length=3, blank=True)
    colors = ArrayField(models.CharField(max_length=10), default=list, blank=True)
    occasions = ArrayField(models.CharField(max_length=10), default=list, blank=True)
    disliked_tags = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    personalization_enabled = models.BooleanField(default=True)


def _weight(value: str):
    return models.DecimalField(max_digits=3, decimal_places=2, default=Decimal(value))


class RecommendationSettings(models.Model):
    """Singleton (pk=1): the ranker's weights and limits (P10-T03), edited in the console → Recommendations."""

    weight_preference = _weight("0.25")
    weight_size = _weight("0.20")
    weight_budget = _weight("0.15")
    weight_compatibility = _weight("0.15")
    weight_freshness = _weight("0.10")
    weight_quality = _weight("0.10")
    weight_popularity = _weight("0.05")
    reason_min_signal = _weight("0.50")  # a reason is shown only for a signal at least this strong (0–1)
    rail_size = models.PositiveSmallIntegerField(default=8)
    candidate_pool = models.PositiveSmallIntegerField(default=400)  # newest products scored per request
    popularity_days = models.PositiveSmallIntegerField(default=30)
    look_max_items = models.PositiveSmallIntegerField(default=8)
    neutral_colors = ArrayField(models.CharField(max_length=10), default=default_neutral_colors, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                   related_name="+")  # fmt: skip
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "recommendation settings"
