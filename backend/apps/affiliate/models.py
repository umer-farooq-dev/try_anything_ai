"""docs/04 §9: outbound clicks to merchants (F8). Conversions from affiliate networks come with a network."""

from django.db import models

from apps.core.models import BaseModel, PublicIdMixin

from .enums import PageContext


class AffiliateClick(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "clk"

    offer = models.ForeignKey("catalog.Offer", on_delete=models.PROTECT, related_name="+")
    subject_hash = models.CharField(max_length=64, blank=True)  # HMAC of the subject, salt rotates monthly
    token_id = models.CharField(max_length=40, db_index=True)
    destination_domain = models.CharField(max_length=255)
    page_context = models.CharField(max_length=12, choices=PageContext.choices, default=PageContext.PDP)
    country = models.CharField(max_length=2, blank=True)

    class Meta:
        # A cached page shares one token between viewers: one click per token and viewer.
        constraints = [models.UniqueConstraint(fields=["token_id", "subject_hash"], name="click_token_subject_unique")]

    def __str__(self):
        return self.public_id
