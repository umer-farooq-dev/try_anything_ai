from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client, TestCase
from django.urls import reverse

from src.configuration.audit import AuditEvent
from src.configuration.models import Currency, Language, SiteConfiguration, Translation, TranslationKey


class Phase2ConfigurationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="product-admin", email="product@example.test", is_staff=True,
        )
        self.user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="configuration",
            codename__in=[
                "view_siteconfiguration", "change_siteconfiguration", "view_language", "add_language",
                "change_language", "view_translation", "add_translation", "change_translation",
                "view_currency", "view_currencyrate",
            ],
        ))
        self.client.force_login(self.user)

    def test_language_creation_is_permission_checked_audited_and_csrf_protected(self):
        url = reverse("website:control-editor-new", args=["language"])
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.user)
        self.assertEqual(csrf_client.post(url, {}).status_code, 403)

        response = self.client.post(url, {
            "code": "ur", "name": "Urdu", "native_name": "Urdu", "direction": "rtl", "enabled": "on",
        })
        self.assertRedirects(response, reverse("website:control-languages"))
        self.assertTrue(Language.objects.filter(code="ur", direction="rtl").exists())
        self.assertTrue(AuditEvent.objects.filter(action="configuration.language.created").exists())

    def test_translation_publish_and_edit_increment_version(self):
        urdu = Language.objects.create(code="ur", name="Urdu", native_name="Urdu", direction="rtl")
        key = TranslationKey.objects.create(namespace="nav", key="home", source_text="Home")
        create_url = reverse("website:control-editor-new", args=["translation"])
        self.client.post(create_url, {
            "language": urdu.pk, "translation_key": key.pk, "value": "Home in Urdu", "status": "published",
        })
        translation = Translation.objects.get(language=urdu, key="nav.home")
        self.assertEqual(translation.version, 1)
        edit_url = reverse("website:control-editor", args=["translation", translation.pk])
        self.client.post(edit_url, {
            "language": urdu.pk, "translation_key": key.pk, "value": "Updated Urdu", "status": "published",
        })
        translation.refresh_from_db()
        self.assertEqual(translation.version, 2)

    def test_disabled_values_cannot_be_selected_as_defaults(self):
        disabled = Currency.objects.create(code="PKR", name="Pakistan rupee", symbol="Rs", enabled=False)
        config = SiteConfiguration.objects.get(pk=1)
        response = self.client.post(reverse("website:control-defaults"), {
            "default_language": config.default_language_id,
            "default_currency": disabled.pk,
        })
        self.assertEqual(response.status_code, 200)
        config.refresh_from_db()
        self.assertEqual(config.default_currency.code, "USD")
        self.assertContains(response, "Select a valid choice")

    def test_user_without_object_permission_cannot_open_editor(self):
        restricted = get_user_model().objects.create_user(
            username="support-viewer", email="support@example.test", is_staff=True,
        )
        restricted.user_permissions.add(Permission.objects.get(
            content_type__app_label="configuration", codename="view_siteconfiguration",
        ))
        self.client.force_login(restricted)
        self.assertEqual(self.client.get(reverse("website:control-editor-new", args=["language"])).status_code, 403)

    def test_staff_cannot_edit_another_account_without_change_user_permission(self):
        target = get_user_model().objects.create_user(username="target", email="target@example.test")
        staff = get_user_model().objects.create_user(username="staff", email="staff@example.test", is_staff=True)
        self.client.force_login(staff)
        self.assertEqual(self.client.get(reverse("accounts:user_update_full", args=[target.pk])).status_code, 403)
        self.assertEqual(self.client.get(reverse("accounts:user_update_full", args=[staff.pk])).status_code, 200)

    def test_mfa_management_route_is_enabled(self):
        response = self.client.get(reverse("mfa_index"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Two-Factor Authentication")
        sessions = self.client.get(reverse("usersessions_list"))
        self.assertEqual(sessions.status_code, 200)
        self.assertContains(sessions, "Sessions")
