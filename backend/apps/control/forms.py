from django import forms

from apps.accounts.enums import LoginProvider


class LoginProviderForm(forms.Form):
    provider = forms.ChoiceField(choices=LoginProvider.choices)
    enabled = forms.BooleanField(required=False)
    client_id = forms.CharField(max_length=255, required=False)
    secret = forms.CharField(max_length=500, required=False, strip=True)  # blank = keep the saved secret
