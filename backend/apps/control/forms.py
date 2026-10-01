from django import forms

from apps.accounts.enums import ConsentPurpose, LoginProvider
from apps.accounts.roles import ROLES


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


class ConsentPolicyForm(forms.Form):
    purpose = forms.ChoiceField(choices=ConsentPurpose.choices)
    version = forms.CharField(max_length=20)


class LoginProviderForm(forms.Form):
    provider = forms.ChoiceField(choices=LoginProvider.choices)
    enabled = forms.BooleanField(required=False)
    client_id = forms.CharField(max_length=255, required=False)
    secret = forms.CharField(max_length=500, required=False, strip=True)  # blank = keep the saved secret
