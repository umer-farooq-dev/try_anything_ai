from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.accounts import roles, services
from apps.core.models import AuditEvent
from apps.localization.models import Country, Currency, CurrencyRate, Language, Translation, TranslationKey
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
L10N = "/control/localization"


def _member(client, role):
    services.sync_roles()
    user = User.objects.create_user(f"{role.replace(' ', '').lower()}@example.com", password=PASSWORD, is_staff=True)
    user.groups.add(Group.objects.get(name=role))
    sign_in_staff(client, User.objects.get(pk=user.pk))
    return user


@pytest.fixture
def product_admin(client):
    return _member(client, roles.PRODUCT_ADMIN)


@pytest.fixture
def french(product_admin, client):
    client.post(
        f"{L10N}/languages/new/", {"code": "fr", "name": "French", "native_name": "Français", "direction": "LTR"}
    )
    return Language.objects.get(code="fr")


def test_P2_T14_add_language_starts_disabled_and_rejects_unknown_codes(client, product_admin, french):
    assert not french.enabled and french.native_name == "Français"
    bad = client.post(f"{L10N}/languages/new/", {"code": "xx", "name": "X", "native_name": "X", "direction": "LTR"})
    assert "not supported" in bad.content.decode() and not Language.objects.filter(code="xx").exists()
    client.post(f"{L10N}/languages/fr/toggle/", {"enabled": "on"})
    assert Language.objects.get(code="fr").enabled
    assert AuditEvent.objects.filter(action="language.saved").exists()


def test_P2_T14_default_language_cannot_be_disabled(client, product_admin):
    page = client.post(f"{L10N}/languages/en/toggle/", {}, follow=True).content.decode()
    assert Language.objects.get(code="en").enabled and "cannot be disabled" in page


def test_P2_T14_translate_draft_then_publish_with_placeholder_check(client, product_admin, french):
    key = TranslationKey.objects.get(namespace="control", key="dashboard.default")  # "Default: {value}"
    url = f"{L10N}/translations/fr/"
    client.post(url, {"key_id": key.pk, "value": "Par défaut"})
    row = Translation.objects.get(language=french, translation_key=key)
    assert row.status == "DRAFT"
    page = client.post(url, {"key_id": key.pk, "value": "Par défaut", "publish": "1"}, follow=True).content.decode()
    assert Translation.objects.get(pk=row.pk).status == "DRAFT" and "placeholders" in page  # {value} missing
    client.post(url, {"key_id": key.pk, "value": "Par défaut : {value}", "publish": "1"})
    assert Translation.objects.get(pk=row.pk).status == "PUBLISHED"
    assert "Par défaut : {value}" in client.get(url + "?state=published&q=dashboard.default").content.decode()


def test_P2_T14_csv_export_import_and_publish_all(client, product_admin, french):
    export = client.get(f"{L10N}/translations/fr/export.csv")
    assert export["Content-Type"] == "text/csv" and "key,source_text,value,status" in export.content.decode()
    csv_text = "key,source_text,value,status\nsite.nav.home,Home,Accueil,\nnope.missing,X,Y,\n"
    from django.core.files.uploadedfile import SimpleUploadedFile

    upload = SimpleUploadedFile("fr.csv", csv_text.encode(), content_type="text/csv")
    page = client.post(f"{L10N}/translations/fr/import/", {"file": upload}, follow=True).content.decode()
    assert "1 saved as draft" in page and "1 unknown" in page
    client.post(f"{L10N}/translations/fr/publish-all/")
    assert Translation.objects.get(language=french, translation_key__key="nav.home").status == "PUBLISHED"


def test_P2_T14_translated_script_is_escaped_on_the_website(client, product_admin, french):
    key = TranslationKey.objects.get(namespace="site", key="hero.title")
    client.post(f"{L10N}/translations/fr/", {"key_id": key.pk, "value": "<script>alert(1)</script>", "publish": "1"})
    client.post(f"{L10N}/languages/fr/toggle/", {"enabled": "on"})
    page = client.get("/fr/").content.decode()
    assert "<script>alert(1)</script>" not in page and "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_P2_T14_currencies_and_rates(client):
    _member(client, roles.BILLING_OPERATOR)
    data = {"code": "eur", "name": "Euro", "symbol": "€", "minor_units": "2", "symbol_position": "AFTER"}
    client.post(f"{L10N}/currencies/new/", data)
    eur = Currency.objects.get(code="EUR")
    assert not eur.enabled
    client.post(f"{L10N}/currencies/USD/toggle/", {})  # the default currency
    assert Currency.objects.get(code="USD").enabled
    rate = {"base": "USD", "quote": "EUR", "effective_at": "2026-10-01T00:00"}
    client.post(f"{L10N}/rates/", rate | {"rate": "0"})
    client.post(f"{L10N}/rates/", rate | {"quote": "USD", "rate": "1.1"})
    assert CurrencyRate.objects.count() == 0  # rate <= 0 and base = quote rejected
    client.post(f"{L10N}/rates/", rate | {"rate": "0.92"})
    assert CurrencyRate.objects.get().rate == Decimal("0.92")


def test_P2_T14_countries_defaults(client, product_admin):
    page = client.get(f"{L10N}/countries/?q=PK").content.decode()
    assert "Pakistan" in page
    client.post(
        f"{L10N}/countries/?q=PK", {"code": "PK", "enabled": "on", "default_language": "en", "default_currency": ""}
    )
    pk = Country.objects.get(code="PK")
    assert pk.default_language is not None and pk.default_language.code == "en" and pk.default_currency is None
    client.post(f"{L10N}/countries/", {"code": "PK", "enabled": "on", "default_language": "zz"})
    pk.refresh_from_db()
    assert pk.default_language is not None and pk.default_language.code == "en"  # unknown language rejected


def test_P2_T14_site_defaults_are_super_admin_only(client, product_admin):
    assert client.get(f"{L10N}/defaults/").status_code == 403


def test_P2_T14_roles_without_localization_permissions_get_403(client):
    _member(client, roles.SUPPORT)
    for url in ("languages/", "translations/en/", "currencies/", "rates/", "countries/", "defaults/"):
        assert client.get(f"{L10N}/{url}").status_code == 403, url


def test_P2_T16_machine_translation_settings_and_review_queue(client, french, django_capture_on_commit_callbacks):
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, root)
    page = client.get("/control/settings/machine-translation/").content.decode()
    assert "DeepL" in page and "Google Cloud Translation" in page
    saved = client.post("/control/settings/machine-translation/", {"provider": "DEEPL", "enabled": "on"})
    assert "Enter the provider" in saved.content.decode()  # no key: stays off
    with django_capture_on_commit_callbacks(execute=True):  # waffle clears its cache on commit
        client.post("/control/settings/machine-translation/", {"provider": "FAKE", "enabled": "on"})
    assert AuditEvent.objects.filter(action="machine_translation.updated").exists()

    with django_capture_on_commit_callbacks(execute=True):
        client.post(
            f"{L10N}/review/fr/translate/"
        )  # French is still disabled: translate before enabling  # French is still disabled: translate before enabling
    row = Translation.objects.filter(language=french, origin="MACHINE").order_by("-updated_at").first()
    assert row is not None and row.status == "DRAFT" and row.value.startswith("[fr] ")
    review = client.get(f"{L10N}/review/fr/").content.decode()
    assert row.translation_key.full_key in review and "Machine" in review
