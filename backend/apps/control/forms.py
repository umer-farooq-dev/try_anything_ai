from django import forms

from apps.accounts.enums import ConsentPurpose, LoginProvider
from apps.accounts.roles import ROLES
from apps.localization.enums import Direction, SymbolPosition


class StaffForm(forms.Form):
    email = forms.EmailField(max_length=254)  # create only; the edit view ignores it
    display_name = forms.CharField(max_length=80, required=False)
    roles = forms.MultipleChoiceField(choices=[(name, name) for name in ROLES], required=False)
    is_superuser = forms.BooleanField(required=False)
    is_active = forms.BooleanField(required=False)
    password = forms.CharField(max_length=128, required=False, strip=False)


class CaptchaForm(forms.Form):
    enabled = forms.BooleanField(required=False)
    site_key = forms.CharField(max_length=255, required=False)
    secret = forms.CharField(max_length=500, required=False)  # blank = keep the saved secret
    risk_threshold = forms.IntegerField(min_value=0, max_value=100)


class MachineTranslationForm(forms.Form):
    provider = forms.CharField(max_length=10)  # validated by the service (Fake only where allowed)
    api_key = forms.CharField(max_length=500, required=False)  # blank = keep the saved key
    enabled = forms.BooleanField(required=False)
    auto_publish = forms.BooleanField(required=False)


class ConsentPolicyForm(forms.Form):
    purpose = forms.ChoiceField(choices=ConsentPurpose.choices)
    version = forms.CharField(max_length=20)


class LoginProviderForm(forms.Form):
    provider = forms.ChoiceField(choices=LoginProvider.choices)
    enabled = forms.BooleanField(required=False)
    client_id = forms.CharField(max_length=255, required=False)
    secret = forms.CharField(max_length=500, required=False, strip=True)  # blank = keep the saved secret


# --- Localization (P2-T14)
class LanguageForm(forms.Form):
    code = forms.CharField(max_length=35)
    name = forms.CharField(max_length=80)
    native_name = forms.CharField(max_length=80)
    direction = forms.ChoiceField(choices=Direction.choices)


class CurrencyForm(forms.Form):
    code = forms.CharField(min_length=3, max_length=3)
    name = forms.CharField(max_length=80)
    symbol = forms.CharField(max_length=8)
    minor_units = forms.IntegerField(min_value=0, max_value=4)
    symbol_position = forms.ChoiceField(choices=SymbolPosition.choices)


class RateForm(forms.Form):
    base = forms.CharField(max_length=3)
    quote = forms.CharField(max_length=3)
    rate = forms.DecimalField(max_digits=20, decimal_places=8)
    effective_at = forms.DateTimeField(input_formats=["%Y-%m-%dT%H:%M"])
    expires_at = forms.DateTimeField(input_formats=["%Y-%m-%dT%H:%M"], required=False)


class CountryForm(forms.Form):
    enabled = forms.BooleanField(required=False)
    default_language = forms.CharField(max_length=35, required=False)
    default_currency = forms.CharField(max_length=3, required=False)


class DefaultsForm(forms.Form):
    language = forms.CharField(max_length=35)
    currency = forms.CharField(max_length=3)


class TranslationForm(forms.Form):
    key_id = forms.IntegerField()
    value = forms.CharField(strip=False, max_length=10000)


class TranslationImportForm(forms.Form):
    file = forms.FileField()
