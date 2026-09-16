from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import IntegrityError, transaction
from django.db.models.deletion import ProtectedError
from django.test import TestCase, override_settings

from src.configuration.models import Currency, Language, SiteConfiguration, Translation, TranslationKey
from src.configuration.services import seed_defaults, translated_text


class FoundationTests(TestCase):
    def test_bootstrap_and_idempotent_seed(self):
        seed_defaults()
        seed_defaults()
        response = self.client.get("/api/v1/bootstrap/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["default_currency"], "USD")
        self.assertEqual(response.json()["default_language"], "en")
        self.assertEqual(SiteConfiguration.objects.count(), 1)
        self.assertEqual(Currency.objects.filter(code="USD").count(), 1)

    def test_default_is_protected_and_configuration_is_singleton(self):
        with self.assertRaises(ProtectedError):
            Currency.objects.get(code="USD").delete()
        config = SiteConfiguration.objects.get(pk=1)
        with self.assertRaises(IntegrityError), transaction.atomic():
            SiteConfiguration.objects.create(pk=2, default_language=config.default_language, default_currency=config.default_currency)

    def test_disabled_language_hidden_and_english_translation_fallback(self):
        english = Language.objects.get(code="en")
        urdu = Language.objects.create(code="ur", name="Urdu", native_name="Urdu", direction="rtl", enabled=False)
        key = TranslationKey.objects.create(namespace="general", key="hello", source_text="Hello")
        Translation.objects.create(
            language=english, translation_key=key, key=key.full_key,
            value="Hello", status=Translation.Status.PUBLISHED,
        )
        Translation.objects.create(
            language=urdu, translation_key=key, key=key.full_key,
            value="Urdu greeting", status=Translation.Status.PUBLISHED,
        )
        self.assertEqual(translated_text("general.hello", "ur"), "Hello")
        self.assertNotIn("ur", [row["code"] for row in self.client.get("/api/v1/bootstrap/").json()["languages"]])

    def test_staff_boundary_and_render(self):
        storefront = self.client.get("/")
        self.assertEqual(storefront.status_code, 200)
        self.assertContains(storefront, "Discover your style. Make it yours.")
        self.assertContains(storefront, "EN / USD")
        self.assertContains(storefront, "storefront/images/banner/banner-media.png")
        self.assertNotContains(storefront, "ADD TO CART")
        self.assertNotContains(storefront, "Pixio")
        self.assertEqual(self.client.get("/control/").status_code, 302)
        user = get_user_model().objects.create_user(username="viewer", email="viewer@example.test", password="test-password")
        self.client.force_login(user)
        self.assertEqual(self.client.get("/control/").status_code, 403)
        user.is_staff = True
        user.save()
        self.assertEqual(self.client.get("/control/").status_code, 403)
        user.user_permissions.add(Permission.objects.get(content_type__app_label="configuration", codename="view_siteconfiguration"))
        self.assertContains(self.client.get("/control/"), "USD")

    def test_storefront_account_action_tracks_authentication_state(self):
        self.assertContains(self.client.get("/"), 'href="/accounts/login/">Sign in</a>')
        user = get_user_model().objects.create_user(
            username="customer",
            email="customer@example.test",
            password="test-password",
        )
        self.client.force_login(user)
        self.assertContains(self.client.get("/"), 'href="/accounts/logout/">Sign out</a>')

    @override_settings(DEBUG=False)
    def test_stock_admin_not_exposed(self):
        self.assertEqual(self.client.get("/admin/").status_code, 404)

    def test_write_not_allowed_to_public_configuration(self):
        self.assertEqual(self.client.post("/api/v1/bootstrap/", {"default_currency": "PKR"}).status_code, 405)
