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


# --- Catalog (P3-T01); enum values are validated by the catalog services


class BrandForm(forms.Form):
    name = forms.CharField(max_length=120)
    slug = forms.CharField(max_length=140, required=False)  # blank = from the name
    country = forms.CharField(max_length=2, required=False)
    tier = forms.CharField(max_length=12)
    status = forms.CharField(max_length=10)
    is_featured = forms.BooleanField(required=False)
    featured_rank = forms.IntegerField(required=False, min_value=0, max_value=32767)
    description = forms.CharField(required=False, max_length=5000)


class CategoryForm(forms.Form):
    name = forms.CharField(max_length=80)
    slug = forms.CharField(max_length=80, required=False)
    parent = forms.CharField(max_length=40, required=False)  # public id, blank = top level
    kind = forms.CharField(max_length=10)
    garment_type = forms.CharField(max_length=9)
    default_tryon_mode = forms.CharField(max_length=16)
    sort_order = forms.IntegerField(min_value=-32768, max_value=32767, initial=0)
    is_active = forms.BooleanField(required=False)


class ProductForm(forms.Form):
    title = forms.CharField(max_length=255)
    description = forms.CharField(required=False, max_length=20000)
    gender = forms.CharField(max_length=6)
    season = forms.CharField(max_length=20, required=False)
    category = forms.CharField(max_length=40)  # public id


class SiteSettingsForm(forms.Form):
    new_arrival_days = forms.IntegerField()
    publish_min_quality = forms.IntegerField()
    past_due_grace_days = forms.IntegerField()
    renewal_reminder_days = forms.IntegerField()
    refund_approval_threshold_amount = forms.DecimalField(max_digits=12, decimal_places=2)
    refund_approval_threshold_currency = forms.CharField(max_length=3)


class HomepageForm(forms.Form):
    show_categories = forms.BooleanField(required=False)
    show_featured_brands = forms.BooleanField(required=False)
    show_new_arrivals = forms.BooleanField(required=False)
    new_arrivals_count = forms.IntegerField()
    hero_product = forms.CharField(max_length=140, required=False)
    show_how_it_works = forms.BooleanField(required=False)
    show_brand_rails = forms.BooleanField(required=False)
    brand_cards_count = forms.IntegerField(required=False)
    brand_rails_count = forms.IntegerField(required=False)
    brand_rail_products = forms.IntegerField(required=False)


class SiteIdentityForm(forms.Form):
    site_name = forms.CharField(max_length=120, widget=forms.TextInput(attrs={"class": "form-control"}))
    tagline = forms.CharField(max_length=240, required=False, widget=forms.TextInput(attrs={"class": "form-control"}))
    logo_url = forms.URLField(max_length=2000, required=False, widget=forms.URLInput(attrs={"class": "form-control"}))
    favicon_url = forms.URLField(
        max_length=2000, required=False, widget=forms.URLInput(attrs={"class": "form-control"})
    )
    theme_key = forms.CharField(max_length=80, widget=forms.TextInput(attrs={"class": "form-control"}))


class NavigationMenuForm(forms.Form):
    location = forms.CharField(max_length=40, widget=forms.TextInput(attrs={"class": "form-control"}))
    version = forms.IntegerField(min_value=1, widget=forms.NumberInput(attrs={"class": "form-control"}))
    items_json = forms.CharField(
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 10}), help_text="JSON array of menu items"
    )


class PageLayoutForm(forms.Form):
    slug = forms.SlugField(max_length=80, widget=forms.TextInput(attrs={"class": "form-control"}))
    version = forms.IntegerField(min_value=1, widget=forms.NumberInput(attrs={"class": "form-control"}))
    sections_json = forms.CharField(
        widget=forms.Textarea(attrs={"class": "form-control", "rows": 12}),
        help_text="JSON array of storefront sections",
    )


# --- Sources (P3-T02); lists are one value per line or comma-separated


class SourceForm(forms.Form):
    brand = forms.CharField(max_length=40)
    name = forms.CharField(max_length=120)
    type = forms.CharField(max_length=14)
    base_url = forms.URLField(max_length=200, assume_scheme="https")
    allowed_domains = forms.CharField(required=False, max_length=2000)
    spider_name = forms.CharField(required=False, max_length=80)
    adapter = forms.CharField(required=False, max_length=80)
    js_rendered_patterns = forms.CharField(required=False, max_length=2000)
    price_minutes = forms.IntegerField()
    new_arrivals_hours = forms.IntegerField()
    full_hours = forms.IntegerField()
    media_days = forms.IntegerField()
    max_concurrency = forms.IntegerField()
    download_delay_s = forms.DecimalField(max_digits=5, decimal_places=2)
    stale_after_hours = forms.IntegerField()
    price_change_alert_percent = forms.DecimalField(max_digits=5, decimal_places=2)
    catalog_drop_alert_percent = forms.DecimalField(max_digits=5, decimal_places=2)
    content_language = forms.CharField(max_length=35)
    ship_scope = forms.CharField(max_length=9)
    ship_countries = forms.CharField(required=False, max_length=2000)
    secret = forms.CharField(required=False, max_length=500, strip=True)  # write-only; blank keeps the stored key
    clear_secret = forms.BooleanField(required=False)


class PolicyForm(forms.Form):
    robots_allows = forms.BooleanField(required=False)
    terms_url = forms.CharField(required=False, max_length=1000)
    terms_summary = forms.CharField(required=False, max_length=10000)
    catalog_display_allowed = forms.BooleanField(required=False)
    media_display_allowed = forms.BooleanField(required=False)
    media_store_allowed = forms.BooleanField(required=False)
    media_transform_allowed = forms.BooleanField(required=False)
    affiliate_program = forms.CharField(required=False, max_length=120)
    notes = forms.CharField(required=False, max_length=10000)
