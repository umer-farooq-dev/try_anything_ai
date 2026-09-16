from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings


class LocalLoginTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_superuser(
            email="admin@example.test", username="local-admin", password="test-only-password",
        )

    @override_settings(ACCOUNT_EMAIL_VERIFICATION="none")
    def test_unverified_admin_can_login_with_password_locally(self):
        response = self.client.post("/accounts/login/?next=/control/", {
            "login": self.user.email, "password": "test-only-password",
        })
        self.assertRedirects(response, "/control/")
        self.assertEqual(int(self.client.session["_auth_user_id"]), self.user.pk)

    @override_settings(ACCOUNT_EMAIL_VERIFICATION="mandatory")
    def test_mandatory_verification_still_blocks_unverified_admin(self):
        response = self.client.post("/accounts/login/?next=/control/", {
            "login": self.user.email, "password": "test-only-password",
        })
        self.assertRedirects(response, "/accounts/confirm-email/", fetch_redirect_response=False)
        self.assertNotIn("_auth_user_id", self.client.session)
