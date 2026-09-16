from django.test import TestCase


class IdentityAPIContractTests(TestCase):
    def test_headless_identity_endpoints_are_versioned_and_available(self):
        expected = {
            "/api/v1/auth/session": (401, 410),
            "/api/v1/auth/login": (400, 401),
            "/api/v1/auth/signup": (400, 401),
            "/api/v1/auth/password/request": (400, 401),
            "/api/v1/auth/sessions": (401, 410),
            "/api/v1/auth/2fa/authenticate": (400, 401),
            "/api/v1/account/providers": (401, 410),
            "/api/v1/account/authenticators": (401, 410),
        }
        for url, statuses in expected.items():
            with self.subTest(url=url):
                response = self.client.get(url) if url.endswith(("session", "sessions", "providers", "authenticators")) else self.client.post(url, {})
                self.assertIn(response.status_code, statuses)
                self.assertNotEqual(response.status_code, 404)

    def test_identity_responses_do_not_issue_legacy_static_tokens(self):
        response = self.client.post("/api/v1/auth/login", {"email": "missing@example.test", "password": "wrong"})
        self.assertNotIn("key", response.json())
        self.assertNotIn("token", response.json())

    def test_mobile_identity_endpoints_are_versioned_and_available(self):
        expected = {
            "/api/v1/mobile/auth/session": (401, 410),
            "/api/v1/mobile/auth/login": (400, 401),
            "/api/v1/mobile/tokens/refresh": (400, 401),
            "/api/v1/mobile/account/authenticators": (401, 410),
        }
        for url, statuses in expected.items():
            with self.subTest(url=url):
                response = self.client.get(url) if url.endswith(("session", "authenticators")) else self.client.post(url, {})
                self.assertIn(response.status_code, statuses)
                self.assertNotEqual(response.status_code, 404)
        self.assertNotEqual(self.client.delete("/api/v1/mobile/auth/session").status_code, 404)

    def test_canonical_identity_contract_is_published(self):
        self.assertEqual(self.client.get("/_allauth/openapi.yaml").status_code, 200)
        self.assertNotEqual(self.client.get("/_allauth/app/v1/auth/login").status_code, 404)
