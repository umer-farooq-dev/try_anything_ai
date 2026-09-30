from django import forms

from apps.accounts.enums import ConsentPurpose, LoginProvider


class ConsentPolicyForm(forms.Form):
    purpose = forms.ChoiceField(choices=ConsentPurpose.choices)
    version = forms.CharField(max_length=20)


class LoginProviderForm(forms.Form):
    provider = forms.ChoiceField(choices=LoginProvider.choices)
    enabled = forms.BooleanField(required=False)
    client_id = forms.CharField(max_length=255, required=False)
    secret = forms.CharField(max_length=500, required=False, strip=True)  # blank = keep the saved secret
