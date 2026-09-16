from unittest.mock import patch

from django.test import TestCase
from django.urls import reverse


class HealthEndpointTests(TestCase):
    def test_liveness_is_public(self):
        response = self.client.get(reverse("api:health-live"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertIn("X-Request-ID", response)

    def test_readiness_checks_database(self):
        with patch("src.core.health.probe_storage", return_value=None):
            response = self.client.get(reverse("api:health-ready"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok", "database": "ok", "cache": "ok", "broker": "disabled", "storage": "ok"})
