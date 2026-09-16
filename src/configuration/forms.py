from django import forms

from .models import Currency, CurrencyRate, Language, SiteConfiguration, Translation, TranslationKey


class StyledModelForm(forms.ModelForm):
    """Small Bootstrap adapter shared by the custom control workspace."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            css_class = "form-check-input" if isinstance(field.widget, forms.CheckboxInput) else "form-control"
            field.widget.attrs["class"] = css_class


class LanguageForm(StyledModelForm):
    class Meta:
        model = Language
        fields = ("code", "name", "native_name", "direction", "enabled")


class CurrencyForm(StyledModelForm):
    class Meta:
        model = Currency
        fields = ("code", "name", "symbol", "minor_units", "symbol_position", "enabled")


class TranslationForm(StyledModelForm):
    class Meta:
        model = Translation
        fields = ("language", "translation_key", "value", "status")
        widgets = {"value": forms.Textarea(attrs={"rows": 5})}

    def save(self, commit=True):
        instance = super().save(commit=False)
        instance.key = instance.translation_key.full_key
        if commit:
            instance.save()
        return instance


class TranslationKeyForm(StyledModelForm):
    class Meta:
        model = TranslationKey
        fields = ("namespace", "key", "source_text", "placeholders", "is_plural")
        widgets = {"source_text": forms.Textarea(attrs={"rows": 4})}


class CurrencyRateForm(StyledModelForm):
    class Meta:
        model = CurrencyRate
        fields = ("base_currency", "quote_currency", "rate", "source", "effective_at", "expires_at", "enabled")
        widgets = {
            "effective_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
            "expires_at": forms.DateTimeInput(attrs={"type": "datetime-local"}, format="%Y-%m-%dT%H:%M"),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["effective_at"].input_formats = ["%Y-%m-%dT%H:%M"]
        self.fields["expires_at"].input_formats = ["%Y-%m-%dT%H:%M"]


class SiteConfigurationForm(StyledModelForm):
    class Meta:
        model = SiteConfiguration
        fields = ("default_language", "default_currency")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["default_language"].queryset = Language.objects.filter(enabled=True)
        self.fields["default_currency"].queryset = Currency.objects.filter(enabled=True)
