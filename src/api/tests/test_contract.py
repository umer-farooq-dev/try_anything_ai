from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import path
from rest_framework.exceptions import Throttled, ValidationError
from rest_framework.permissions import AllowAny
from rest_framework.views import APIView

from src.configuration.models import SiteConfiguration


class InvalidView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request):
        raise ValidationError({"name": ["This field is required."]})


class BusyView(InvalidView):
    def get(self, request):
        raise Throttled(wait=5)


class BrokenView(InvalidView):
    def get(self, request):
        raise RuntimeError("private-database-credential")


urlpatterns = [
    path("api/invalid/", InvalidView.as_view()),
    path("api/busy/", BusyView.as_view()),
    path("api/broken/", BrokenView.as_view()),
]


@override_settings(ROOT_URLCONF=__name__)
class ErrorContractTests(SimpleTestCase):
    def test_validation_fields_and_trace_are_preserved(self):
        response = self.client.get("/api/invalid/", HTTP_X_REQUEST_ID="contract-request-123")
        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.json()["field_errors"], {"name": ["This field is required."]})
        self.assertEqual(response.json()["trace_id"], response["X-Request-ID"])
        self.assertEqual(response["Content-Type"], "application/problem+json")
        self.assertEqual(response["X-API-Version"], "1")

    def test_retry_after_and_method_headers_survive(self):
        response = self.client.get("/api/busy/")
        self.assertEqual(response["Retry-After"], "5")
        self.assertTrue(response.json()["retryable"])
        response = self.client.post("/api/invalid/")
        self.assertEqual(response.status_code, 405)
        self.assertIn("GET", response["Allow"])

    @override_settings(DEBUG=True)
    def test_unexpected_error_does_not_leak_debug_page(self):
        self.client.raise_request_exception = False
        response = self.client.get("/api/broken/")
        self.assertEqual(response.status_code, 500)
        self.assertNotIn(b"private-database-credential", response.content)
        self.assertEqual(response.json()["code"], "internal_error")

    @override_settings(DEBUG=True)
    def test_unknown_route_uses_problem_envelope(self):
        response = self.client.get("/api/not-a-route/")
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["code"], "not_found")
        self.assertEqual(response["X-Content-Type-Options"], "nosniff")


class DependencyFailureTests(TestCase):
    def test_unseeded_configuration_fails_closed(self):
        SiteConfiguration.objects.all().delete()
        response = self.client.get("/api/v1/bootstrap/")
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.json()["code"], "service_unavailable")

    def test_failed_dependency_is_not_publicly_disclosed(self):
        with patch("src.api.views.readiness", return_value={"database": "error", "cache": "ok", "storage": "ok", "broker": "disabled"}):
            response = self.client.get("/api/v1/health/ready/")
        self.assertEqual(response.status_code, 503)
        self.assertNotIn("database", response.json())
        self.assertTrue(response.json()["retryable"])
