from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from src.configuration.models import Currency, CurrencyRate, Language, Translation, TranslationKey
from src.configuration.services import convert_money, translated_text


class LocalizationAndCurrencyTests(TestCase):
    def setUp(self):
        self.english = Language.objects.get(code="en")
        self.user = get_user_model().objects.create_user(
            username="localizer", email="localizer@example.test", is_staff=True,
        )
        self.user.user_permissions.add(*Permission.objects.filter(
            codename__in=[
                "view_siteconfiguration", "view_translation", "add_translation", "change_translation",
                "view_translationkey", "add_translationkey", "change_translationkey",
            ],
        ))
        self.client.force_login(self.user)

    def test_placeholder_contract_blocks_invalid_publication(self):
        key = TranslationKey(
            namespace="cart", key="items", source_text="{count} items", placeholders=["count"], is_plural=True,
        )
        key.full_clean()
        key.save()
        invalid = Translation(
            language=self.english, translation_key=key, key=key.full_key,
            value="Items", status=Translation.Status.PUBLISHED,
        )
        with self.assertRaises(ValidationError):
            invalid.full_clean()

    def test_rtl_resolution_and_stored_xss_are_safe(self):
        urdu = Language.objects.create(code="ur", name="Urdu", native_name="Urdu", direction="rtl")
        key = TranslationKey.objects.create(namespace="nav", key="home", source_text="Home")
        Translation.objects.create(
            language=urdu, translation_key=key, key=key.full_key,
            value='<script>alert("x")</script>', status=Translation.Status.PUBLISHED,
        )
        page = self.client.get(reverse("website:control-translations"))
        self.assertContains(page, "&lt;script&gt;")
        self.assertNotContains(page, '<script>alert("x")</script>')
        storefront = self.client.get("/", HTTP_COOKIE="language=ur")
        self.assertContains(storefront, '<html lang="ur" dir="rtl">')
        bootstrap = self.client.get("/api/v1/bootstrap/?language=ur").json()
        self.assertEqual((bootstrap["active_language"], bootstrap["direction"]), ("ur", "rtl"))

    def test_translation_cache_is_invalidated_after_editor_update(self):
        key = TranslationKey.objects.create(namespace="nav", key="home", source_text="Home")
        item = Translation.objects.create(
            language=self.english, translation_key=key, key=key.full_key,
            value="Home", status=Translation.Status.PUBLISHED,
        )
        self.assertEqual(translated_text(key.full_key), "Home")
        self.client.post(reverse("website:control-editor", args=["translation", item.pk]), {
            "language": self.english.pk, "translation_key": key.pk,
            "value": "Homepage", "status": Translation.Status.PUBLISHED,
        })
        self.assertEqual(translated_text(key.full_key), "Homepage")

    def test_csv_import_is_atomic_and_exported(self):
        TranslationKey.objects.create(namespace="nav", key="home", source_text="Home")
        bad_csv = b"language,namespace,key,value,status\nen,nav,home,Homepage,published\nxx,nav,home,Bad,published\n"
        response = self.client.post(reverse("website:control-translations-import"), {
            "file": SimpleUploadedFile("translations.csv", bad_csv, content_type="text/csv"),
        })
        self.assertRedirects(response, reverse("website:control-translations"))
        self.assertFalse(Translation.objects.filter(key="nav.home").exists())
        good_csv = b"language,namespace,key,value,status\nen,nav,home,Homepage,published\n"
        self.client.post(reverse("website:control-translations-import"), {
            "file": SimpleUploadedFile("translations.csv", good_csv, content_type="text/csv"),
        })
        exported = self.client.get(reverse("website:control-translations-export"))
        self.assertEqual(exported.status_code, 200)
        self.assertIn("en,nav,home,Homepage,published", exported.content.decode())

    def test_conversion_rounding_and_stale_rate_fallback(self):
        usd = Currency.objects.get(code="USD")
        kwd = Currency.objects.create(code="KWD", name="Kuwaiti dinar", symbol="KD", minor_units=3)
        CurrencyRate.objects.create(
            base_currency=usd, quote_currency=kwd, rate=Decimal("0.306725"),
            effective_at=timezone.now() - timedelta(hours=1), expires_at=timezone.now() + timedelta(hours=1),
        )
        converted = convert_money("10.00", "USD", "KWD")
        self.assertEqual(converted["amount"], Decimal("3.067"))
        CurrencyRate.objects.filter(base_currency=usd, quote_currency=kwd).update(expires_at=timezone.now())
        self.assertIsNone(convert_money("10.00", "USD", "KWD"))
