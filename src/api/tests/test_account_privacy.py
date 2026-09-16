from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from src.configuration.audit import AuditEvent
from src.configuration.models import Language
from src.services.accounts.models import AccountDeletionRequest, ConsentRecord
from src.services.accounts.tasks import process_due_account_deletions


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
        record = ConsentRecord.objects.get(user=self.user)
        record.granted = False
        with self.assertRaises(ValidationError):
            record.save()
        with self.assertRaises(ValidationError):
            ConsentRecord.objects.filter(pk=record.pk).update(granted=False)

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

    def test_due_deletion_worker_removes_only_expired_requests(self):
        due_user = get_user_model().objects.create_user(username="due", email="due@example.test")
        future_user = get_user_model().objects.create_user(username="future", email="future@example.test")
        AccountDeletionRequest.objects.create(
            user=due_user, scheduled_for=timezone.now() - timedelta(seconds=1),
        )
        AccountDeletionRequest.objects.create(
            user=future_user, scheduled_for=timezone.now() + timedelta(days=1),
        )
        result = process_due_account_deletions()
        self.assertEqual(result, {"deleted": 1})
        self.assertFalse(get_user_model().objects.filter(pk=due_user.pk).exists())
        self.assertTrue(get_user_model().objects.filter(pk=future_user.pk).exists())
        self.assertTrue(AuditEvent.objects.filter(action="account.deletion_completed").exists())

    def test_profile_preferences_validate_language_and_timezone(self):
        urdu = Language.objects.create(code="ur", name="Urdu", native_name="Urdu", direction="rtl")
        self.client.force_login(self.user)
        url = reverse("api:account-preferences")
        response = self.client.patch(url, {"preferred_language": "ur", "timezone": "Asia/Karachi"}, content_type="application/json")
        self.assertEqual(response.status_code, 200)
        self.user.refresh_from_db()
        self.assertEqual(self.user.preferred_language, urdu)
        self.assertEqual(self.user.timezone, "Asia/Karachi")
        invalid = self.client.patch(url, {"timezone": "Mars/Olympus"}, content_type="application/json")
        self.assertEqual(invalid.status_code, 400)
