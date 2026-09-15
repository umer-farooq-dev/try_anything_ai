from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse


class ManagementWritePermissionTests(TestCase):
    def test_anonymous_user_cannot_create_country(self):
        response = self.client.post(
            reverse("management:country_create"),
            {"name": "Pakistan", "short_name": "PK"},
        )

        self.assertEqual(response.status_code, 302)

    def test_authenticated_user_without_permission_cannot_create_country(self):
        user = get_user_model().objects.create_user(
            username="shopper",
            email="shopper@example.com",
            password="test-password-123",
        )
        self.client.force_login(user)

        response = self.client.post(
            reverse("management:country_create"),
            {"name": "Pakistan", "short_name": "PK"},
        )

        self.assertEqual(response.status_code, 403)

