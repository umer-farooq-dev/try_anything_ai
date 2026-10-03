"""docs/04 §12: brand partners, agreements and aggregate reports (Phase 11). No individual user data lives here."""

from django.conf import settings
from django.db import models

from apps.core.models import BaseModel, PublicIdMixin

from .enums import PartnerStatus

RIGHTS = ("catalog", "media_display", "media_store", "media_transform_3d", "vton", "affiliate")


def default_rights() -> dict:
    return dict.fromkeys(RIGHTS, False)


class BrandPartner(PublicIdMixin, BaseModel):
    PUBLIC_ID_PREFIX = "ptn"

    brand = models.OneToOneField("catalog.Brand", on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=11, choices=PartnerStatus.choices, default=PartnerStatus.PROSPECT)
    contact = models.JSONField(default=dict, blank=True)  # {name, email, phone} — staff-only, never in reports
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                              related_name="+")  # fmt: skip

    def __str__(self):
        return self.public_id


class PartnerAgreement(BaseModel):
    partner = models.ForeignKey(BrandPartner, on_delete=models.CASCADE, related_name="agreements")
    rights = models.JSONField(default=default_rights)
    commission_terms = models.TextField(blank=True)
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField(null=True, blank=True)
    document_key = models.CharField(max_length=300, blank=True)
    rights_revoked_at = models.DateTimeField(null=True, blank=True)  # the end-of-agreement flow ran (P11)

    class Meta:
        ordering = ["-starts_at", "-id"]

    def __str__(self):
        return f"{self.partner_id}:{self.starts_at:%Y-%m-%d}"


class BrandReport(PublicIdMixin, models.Model):
    PUBLIC_ID_PREFIX = "rpt"

    partner = models.ForeignKey(BrandPartner, on_delete=models.CASCADE, related_name="reports")
    period_start = models.DateField()
    period_end = models.DateField()
    metrics = models.JSONField(default=dict)
    object_key = models.CharField(max_length=300, blank=True)  # exports bucket (ADR-008), signed link only
    generated_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                                     related_name="+")  # fmt: skip
    generated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-generated_at"]

    def __str__(self):
        return self.public_id


class SourceMigration(BaseModel):
    """P11-T05 record: which source moved to which, how many variants matched, and what needs manual review."""

    source = models.ForeignKey("ingestion.MerchantSource", on_delete=models.PROTECT, related_name="+")
    target = models.ForeignKey("ingestion.MerchantSource", on_delete=models.PROTECT, related_name="+")
    matched = models.PositiveIntegerField(default=0)
    new_items = models.PositiveIntegerField(default=0)
    unmatched = models.JSONField(default=list, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.SET_NULL, related_name="+")

    def __str__(self):
        return f"{self.source_id}->{self.target_id}"


class PartnerSettings(models.Model):
    """Singleton (pk=1), console → Advanced → Partner settings."""

    min_cohort = models.PositiveSmallIntegerField(default=20)  # counts below this show as "<20" in reports
    expiry_warning_days = models.PositiveSmallIntegerField(default=30)
    demo_link_days = models.PositiveSmallIntegerField(default=14)
    takedown_sla_hours = models.PositiveSmallIntegerField(default=24)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return "partner settings"
