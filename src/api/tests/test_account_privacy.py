from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from src.configuration.audit import AuditEvent
from src.services.accounts.models import AccountDeletionRequest, ConsentRecord


class AccountPrivacyAPITests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="shopper", email="shopper@example.test", password="safe-test-password",
        )

    def test_privacy_endpoints_require_authentication(self):
        for name in ("api:account-consents", "api:account-export", "api:account-deletion"):
            self.assertIn(self.client.get(reverse(name)).status_code, (401, 403))

    def test_consent_history_is_versioned_and_duplicate_safe(self):
        self.client.force_login(self.user)
        url = reverse("api:account-consents")
        payload = {"kind": "privacy", "granted": True, "policy_version": "2026-09"}
        self.assertEqual(self.client.post(url, payload).status_code, 201)
        self.assertEqual(self.client.post(url, payload).status_code, 409)
        self.assertEqual(ConsentRecord.objects.filter(user=self.user).count(), 1)
        self.assertEqual(self.client.get(url).json()[0]["policy_version"], "2026-09")

    def test_export_excludes_credentials_and_disables_cache(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("api:account-export"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Cache-Control"], "no-store")
        self.assertEqual(response["Content-Disposition"], 'attachment; filename="tryanything-data.json"')
        self.assertNotIn("password", response.json()["profile"])
        self.assertTrue(AuditEvent.objects.filter(action="account.data_exported").exists())

    def test_deletion_has_cooling_off_period_and_can_be_cancelled(self):
        self.client.force_login(self.user)
        url = reverse("api:account-deletion")
        first = self.client.post(url)
        self.assertEqual(first.status_code, 201)
        second = self.client.post(url)
        self.assertEqual(second.status_code, 200)
        self.assertEqual(AccountDeletionRequest.objects.filter(status="scheduled").count(), 1)
        cancelled = self.client.delete(url)
        self.assertEqual(cancelled.status_code, 200)
        self.assertEqual(cancelled.json()["status"], "cancelled")
        self.assertEqual(self.client.delete(url).status_code, 404)
