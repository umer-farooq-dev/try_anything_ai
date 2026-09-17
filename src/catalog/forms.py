from django import forms

from .models import MerchantSource


class MerchantSourceForm(forms.ModelForm):
    class Meta:
        model = MerchantSource
        fields = ("code", "name", "source_type", "enabled", "publication_allowed", "config")
        widgets = {"config": forms.Textarea(attrs={"rows": 8})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs["class"] = "form-check-input" if isinstance(field.widget, forms.CheckboxInput) else "form-control"

