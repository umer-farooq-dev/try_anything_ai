from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from src.catalog.models import MerchantSource
from src.configuration.audit import AuditEvent
from src.configuration.models import Currency, Language, Translation, TranslationKey


class ControlWorkspaceTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="reviewer", email="reviewer@example.test", is_staff=True,
        )
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label="configuration", codename="view_siteconfiguration",
        ))
        self.user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="configuration", codename__in=["view_language", "view_currency"],
        ))
        self.client.force_login(self.user)

    def test_live_configuration_counts_and_no_demo_content(self):
        language = Language.objects.create(code="ur", name="Urdu", native_name="Urdu", direction="rtl")
        key = TranslationKey.objects.create(namespace="general", key="greeting", source_text="Hello")
        Translation.objects.create(language=language, translation_key=key, key=key.full_key, value="Hello")
        Currency.objects.create(code="PKR", name="Pakistan rupee", symbol="Rs", enabled=False)
        response = self.client.get("/control/")
        self.assertEqual(response.context["language_count"], 2)
        self.assertEqual(response.context["currency_count"], 1)
        self.assertEqual(response.context["translation_count"], 1)
        for sample in ("24k", "Bounce Rate", "Audience Overview", "Ecommerce", "UI Elements", "avatar-1.jpg", "apexcharts", "Upgrade your plan"):
            self.assertNotContains(response, sample)
        self.assertContains(response, "TryAnything AI")
        self.assertContains(response, "USD")
        self.assertContains(self.client.get("/control/languages/"), "RTL")
        self.assertContains(self.client.get("/control/currencies/"), "Pakistan rupee")
        self.assertContains(self.client.get("/control/currencies/"), "Disabled")
        self.assertEqual(self.client.get("/control/preview/ecommerce-index/").status_code, 404)

    def test_configuration_values_are_escaped_and_list_does_not_accept_writes(self):
        Currency.objects.filter(code="USD").update(name='<script>alert("currency")</script>')
        response = self.client.get("/control/currencies/")
        self.assertContains(response, "&lt;script&gt;")
        self.assertNotContains(response, '<script>alert("currency")</script>')
        self.assertEqual(self.client.post("/control/currencies/", {"code": "EUR"}).status_code, 405)
        self.assertFalse(Currency.objects.filter(code="EUR").exists())
        self.assertIn("no-store", response["Cache-Control"])

    def test_audit_requires_its_own_permission_and_is_paginated(self):
        self.assertNotContains(self.client.get("/control/"), "Activity Log")
        self.assertEqual(self.client.get("/control/activity/").status_code, 403)
        self.user.user_permissions.add(Permission.objects.get(
            content_type__app_label="configuration", codename="view_auditevent",
        ))
        AuditEvent.objects.bulk_create([AuditEvent(action="fixture.recorded") for _ in range(30)])
        response = self.client.get("/control/activity/")
        self.assertContains(response, "fixture.recorded")
        self.assertEqual(len(response.context["events"]), 25)
        second_page = self.client.get("/control/activity/?page=2")
        self.assertEqual(second_page.context["events"].number, 2)
        self.assertTrue(AuditEvent.objects.filter(action="control.activity.viewed", actor_id_snapshot=str(self.user.pk)).exists())

    def test_status_distinguishes_failures_and_disabled_services(self):
        with patch("src.website.control.readiness", return_value={
            "database": "ok", "cache": "error", "broker": "disabled", "storage": "ok",
        }) as probe:
            response = self.client.get("/control/status/")
        probe.assert_called_once_with()
        self.assertContains(response, "Unavailable")
        self.assertContains(response, "Not enabled")
        self.assertContains(response, "Background job execution is not tested")

    def test_every_workspace_screen_checks_staff_permission(self):
        self.user.is_staff = False
        self.user.save()
        for url in ("/control/", "/control/languages/", "/control/currencies/", "/control/status/", "/control/activity/"):
            self.assertEqual(self.client.get(url).status_code, 403)

    def test_catalog_source_workspace_is_permission_scoped_and_audited(self):
        self.user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="catalog",
            codename__in=["view_merchantsource", "add_merchantsource", "change_merchantsource", "manage_source"],
        ))
        response = self.client.get(reverse("website:control-sources"))
        self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("website:control-source-new"), {
            "code": "catalog-feed", "name": "Catalog Feed", "source_type": "affiliate_feed",
            "enabled": "on", "freshness_hours": 24, "price_change_alert_percent": 50,
            "catalog_drop_alert_percent": 30, "max_retries": 3, "config": "{}",
        })
        self.assertRedirects(response, reverse("website:control-sources"))
        source = MerchantSource.objects.get(code="catalog-feed")
        self.assertFalse(source.publication_allowed)
        self.assertTrue(AuditEvent.objects.filter(action="catalog.source.created", target=f"source:{source.pk}").exists())

    def test_catalog_import_requires_custom_permission_and_records_dead_letters(self):
        source = MerchantSource.objects.create(code="import-feed", name="Import Feed", source_type="manual")
        url = reverse("website:control-source-import", args=[source.pk])
        self.assertEqual(self.client.get(url).status_code, 403)
        self.user.user_permissions.add(*Permission.objects.filter(
            content_type__app_label="catalog", codename__in=["manage_source", "view_merchantsource"],
        ))
        response = self.client.post(url, {"file": SimpleUploadedFile(
            "feed.json", b'[{"external_id":"bad","product":{},"variant":{},"offer":{}}]', content_type="application/json",
        )})
        self.assertRedirects(response, reverse("website:control-sources"))
        self.assertContains(self.client.get(reverse("website:control-sources")), "bad")
