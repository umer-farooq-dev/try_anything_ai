from django.core.validators import RegexValidator
from django.db import models
from django.db.models import Q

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


class Translation(models.Model):
    language = models.ForeignKey(Language, on_delete=models.CASCADE)
    key = models.CharField(max_length=160)
    value = models.TextField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["language", "key"], name="translation_language_key")]

    def __str__(self):
        return f"{self.language.code}: {self.key}"


class FeatureFlag(models.Model):
    key = models.SlugField(max_length=100, unique=True)
    enabled = models.BooleanField(default=False)
    description = models.CharField(max_length=200, blank=True, default="")

    def __str__(self):
        return self.key
