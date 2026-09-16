from string import Formatter

from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .audit import AuditEvent  # noqa: F401 - register the audit model with this app


class Language(models.Model):
    code = models.CharField(max_length=35, unique=True, validators=[RegexValidator(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")])
    name = models.CharField(max_length=80)
    native_name = models.CharField(max_length=80)
    direction = models.CharField(max_length=3, choices=[("ltr", "LTR"), ("rtl", "RTL")], default="ltr")
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.CheckConstraint(condition=Q(direction__in=["ltr", "rtl"]), name="language_direction_valid")]

    def __str__(self):
        return self.name


class Currency(models.Model):
    code = models.CharField(max_length=3, unique=True, validators=[RegexValidator(r"^[A-Z]{3}$")])
    name = models.CharField(max_length=80)
    symbol = models.CharField(max_length=8)
    minor_units = models.PositiveSmallIntegerField(default=2)
    symbol_position = models.CharField(max_length=6, choices=[("before", "Before"), ("after", "After")], default="before")
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [
            models.CheckConstraint(condition=Q(minor_units__lte=4), name="currency_precision_valid"),
            models.CheckConstraint(condition=Q(symbol_position__in=["before", "after"]), name="currency_symbol_position_valid"),
        ]

    def __str__(self):
        return self.code


class SiteConfiguration(models.Model):
    """One row and protected references prevent competing or deleted defaults."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    default_language = models.ForeignKey(Language, on_delete=models.PROTECT)
    default_currency = models.ForeignKey(Currency, on_delete=models.PROTECT)

    class Meta:
        constraints = [models.CheckConstraint(condition=Q(id=1), name="configuration_singleton")]

    def __str__(self):
        return "Site configuration"


class TranslationKey(models.Model):
    namespace = models.SlugField(max_length=60, default="general")
    key = models.SlugField(max_length=100)
    source_text = models.TextField()
    placeholders = models.JSONField(default=list, blank=True)
    is_plural = models.BooleanField(default=False)

    class Meta:
        ordering = ["namespace", "key"]
        constraints = [models.UniqueConstraint(fields=["namespace", "key"], name="translation_key_namespace_key")]

    def __str__(self):
        return self.full_key

    @property
    def full_key(self):
        return f"{self.namespace}.{self.key}"

    def clean(self):
        parsed = sorted({name for _, name, _, _ in Formatter().parse(self.source_text) if name})
        declared = sorted(set(self.placeholders))
        if parsed != declared:
            raise ValidationError({"placeholders": "Declared placeholders must exactly match the source text."})
        if self.is_plural and "count" not in declared:
            raise ValidationError({"placeholders": "Plural keys must declare a count placeholder."})

class Translation(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"

    language = models.ForeignKey(Language, on_delete=models.CASCADE)
    key = models.CharField(max_length=160)
    translation_key = models.ForeignKey(
        TranslationKey, on_delete=models.PROTECT, related_name="translations",
    )
    value = models.TextField()
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.DRAFT)
    version = models.PositiveIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["language", "key"], name="translation_language_key")]

    def __str__(self):
        return f"{self.language.code}: {self.key}"

    def clean(self):
        if self.translation_key_id:
            self.key = self.translation_key.full_key
            if self.status == self.Status.PUBLISHED:
                actual = sorted({name for _, name, _, _ in Formatter().parse(self.value) if name})
                expected = sorted(set(self.translation_key.placeholders))
                if actual != expected:
                    raise ValidationError({"value": "Translation placeholders must match the English source."})


class CurrencyRate(models.Model):
    base_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="base_rates")
    quote_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="quote_rates")
    rate = models.DecimalField(max_digits=20, decimal_places=8)
    source = models.CharField(max_length=80, default="manual")
    effective_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="currency_rates_updated",
    )
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-effective_at", "base_currency__code", "quote_currency__code"]
        constraints = [
            models.CheckConstraint(condition=Q(rate__gt=0), name="currency_rate_positive"),
            models.CheckConstraint(condition=~Q(base_currency=models.F("quote_currency")), name="currency_rate_distinct_pair"),
            models.UniqueConstraint(
                fields=["base_currency", "quote_currency", "effective_at"],
                name="currency_rate_pair_effective_unique",
            ),
        ]

    def __str__(self):
        return f"{self.base_currency.code}/{self.quote_currency.code}: {self.rate}"

    def clean(self):
        if self.expires_at and self.expires_at <= self.effective_at:
            raise ValidationError({"expires_at": "Expiry must be later than the effective time."})

    @property
    def is_stale(self):
        return bool(self.expires_at and self.expires_at <= timezone.now())


class FeatureFlag(models.Model):
    key = models.SlugField(max_length=100, unique=True)
    enabled = models.BooleanField(default=False)
    description = models.CharField(max_length=200, blank=True, default="")

    def __str__(self):
        return self.key
