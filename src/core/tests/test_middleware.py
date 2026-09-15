from django.test import SimpleTestCase


class RequestIDMiddlewareTests(SimpleTestCase):
    def test_generates_request_id(self):
        response = self.client.get("/api/v1/health/live/")

        self.assertRegex(response["X-Request-ID"], r"^[0-9a-f]{32}$")

    def test_preserves_valid_request_id(self):
        response = self.client.get(
            "/api/v1/health/live/", HTTP_X_REQUEST_ID="client-request-123"
        )

        self.assertEqual(response["X-Request-ID"], "client-request-123")

