"""Languages, currencies, countries and UI translations (docs/04 §13, ADR-025/026/027)."""

from django.conf import settings
from django.contrib.postgres.fields import ArrayField
from django.core.validators import RegexValidator
from django.db import models
from django.db.models import F, Q

from apps.core.models import BaseModel, ImmutableModel

from .enums import Direction, MachineTranslator, SymbolPosition, TranslationOrigin, TranslationStatus


class Language(BaseModel):
    code = models.CharField(
        max_length=35, unique=True, validators=[RegexValidator(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")]
    )
    name = models.CharField(max_length=80)
    native_name = models.CharField(max_length=80)
    direction = models.CharField(max_length=3, choices=Direction.choices, default=Direction.LTR)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]

    def __str__(self):
        return self.code


class Currency(BaseModel):
    code = models.CharField(max_length=3, unique=True, validators=[RegexValidator(r"^[A-Z]{3}$")])
    name = models.CharField(max_length=80)
    symbol = models.CharField(max_length=8)
    minor_units = models.PositiveSmallIntegerField(default=2)
    symbol_position = models.CharField(max_length=6, choices=SymbolPosition.choices, default=SymbolPosition.BEFORE)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ["code"]
        constraints = [models.CheckConstraint(condition=Q(minor_units__lte=4), name="currency_minor_units_max_4")]

    def __str__(self):
        return self.code


class CurrencyRate(BaseModel, ImmutableModel):
    """1 base = rate quote. Corrections are new rows; used only for estimated display conversions."""

    base_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="+")
    quote_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="+")
    rate = models.DecimalField(max_digits=20, decimal_places=8)
    source = models.CharField(max_length=80, default="manual")
    effective_at = models.DateTimeField()
    expires_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=Q(rate__gt=0), name="currency_rate_positive"),
            models.CheckConstraint(condition=~Q(base_currency=F("quote_currency")), name="currency_rate_distinct_pair"),
            models.CheckConstraint(
                condition=Q(expires_at__isnull=True) | Q(expires_at__gt=F("effective_at")),
                name="currency_rate_expiry_after_effective",
            ),
            models.UniqueConstraint(
                fields=["base_currency", "quote_currency", "effective_at"], name="currency_rate_pair_effective_unique"
            ),
        ]

    def __str__(self):
        return f"{self.base_currency_id}->{self.quote_currency_id} {self.rate}"


class Country(BaseModel):
    code = models.CharField(max_length=2, unique=True, validators=[RegexValidator(r"^[A-Z]{2}$")])
    name = models.CharField(max_length=80)
    enabled = models.BooleanField(default=True)
    default_language = models.ForeignKey(Language, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    default_currency = models.ForeignKey(Currency, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")

    class Meta:
        ordering = ["code"]
        verbose_name_plural = "countries"

    def __str__(self):
        return self.code


class TranslationKey(BaseModel):
    """A UI string: `<namespace>.<key>` with its English source text and declared `{placeholders}`."""

    namespace = models.SlugField(max_length=60)
    key = models.SlugField(max_length=100)
    source_text = models.TextField()
    placeholders = ArrayField(models.CharField(max_length=40), default=list, blank=True)
    is_plural = models.BooleanField(default=False)

    class Meta:
        ordering = ["namespace", "key"]
        constraints = [models.UniqueConstraint(fields=["namespace", "key"], name="translation_key_unique")]

    def __str__(self):
        return self.full_key

    @property
    def full_key(self) -> str:
        return f"{self.namespace}.{self.key}"


class Translation(BaseModel):
    language = models.ForeignKey(Language, on_delete=models.PROTECT, related_name="translations")
    translation_key = models.ForeignKey(TranslationKey, on_delete=models.PROTECT, related_name="translations")
    value = models.TextField()
    origin = models.CharField(max_length=7, choices=TranslationOrigin.choices, default=TranslationOrigin.MANUAL)
    status = models.CharField(max_length=9, choices=TranslationStatus.choices, default=TranslationStatus.DRAFT)
    source_hash = models.CharField(max_length=64)
    is_outdated = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    published_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["language", "translation_key"], name="translation_language_key_unique")
        ]
        indexes = [models.Index(fields=["language", "status"])]

    def __str__(self):
        return f"{self.language_id}:{self.translation_key_id}"


class TranslationRow(BaseModel):
    """docs/04 §0 'Translation rows': shared fields of every `<Owner>Translation` (owner FK + translated fields
    are added by the concrete model, with a unique (owner, language) constraint). Served only when PUBLISHED."""

    language = models.ForeignKey(Language, on_delete=models.PROTECT, related_name="+")
    origin = models.CharField(max_length=7, choices=TranslationOrigin.choices, default=TranslationOrigin.MANUAL)
    status = models.CharField(max_length=9, choices=TranslationStatus.choices, default=TranslationStatus.DRAFT)
    source_hash = models.CharField(max_length=64)
    is_outdated = models.BooleanField(default=False)
    version = models.PositiveIntegerField(default=1)
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )
    published_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        abstract = True


class LocalizationSettings(models.Model):
    """Singleton (id = 1). Changing defaults never rewrites stored prices, offers or invoices."""

    id = models.PositiveSmallIntegerField(primary_key=True, default=1, editable=False)
    default_language = models.ForeignKey(Language, on_delete=models.PROTECT, related_name="+")
    default_currency = models.ForeignKey(Currency, on_delete=models.PROTECT, related_name="+")
    auto_publish_machine = models.BooleanField(default=False)

    class Meta:
        verbose_name_plural = "localization settings"
        constraints = [models.CheckConstraint(condition=Q(id=1), name="localization_settings_singleton")]

    def __str__(self):
        return "Localization settings"


class MachineTranslationConfig(BaseModel):
    """Singleton (pk=1): the machine-translation provider and its API key (OQ-11, ADR-026/031).

    On/off is the `auto_translate` waffle switch, flipped from the same console screen.
    """

    provider = models.CharField(max_length=10, choices=MachineTranslator.choices, default=MachineTranslator.DEEPL)
    api_key_encrypted = models.TextField(blank=True)  # core.crypto token; never displayed
    last_error = models.CharField(max_length=40, blank=True)  # error code of the last failed run, "" = fine
    last_error_at = models.DateTimeField(null=True, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+"
    )

    def __str__(self):
        return f"machine-translation({self.provider})"

    @property
    def has_key(self) -> bool:
        return bool(self.api_key_encrypted)
