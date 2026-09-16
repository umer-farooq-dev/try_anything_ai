from html.parser import HTMLParser

from django.contrib.auth import get_user_model
from django.contrib.staticfiles import finders
from django.test import TestCase, override_settings


class StaticReferences(HTMLParser):
    def __init__(self):
        super().__init__()
        self.paths = set()

    def handle_starttag(self, tag, attrs):
        for key, value in attrs:
            if key in {"src", "href"} and value and value.startswith("/static/"):
                self.paths.add(value.removeprefix("/static/"))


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

    @override_settings(ACCOUNT_EMAIL_VERIFICATION="none")
    def test_default_staff_login_and_old_dashboard_reach_rizz(self):
        response = self.client.post("/accounts/login/", {
            "login": self.user.email, "password": "test-only-password",
        }, follow=True)
        self.assertEqual(response.redirect_chain[-1][0], "/control/")
        self.assertTemplateUsed(response, "control/rizz/pages/index.html")
        self.assertRedirects(self.client.get("/dashboard/"), "/control/")

    def test_rizz_pages_render_and_local_assets_exist(self):
        self.client.force_login(self.user)
        for url in ("/control/", "/control/languages/", "/control/currencies/", "/control/activity/", "/accounts/logout/"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            parser = StaticReferences()
            parser.feed(response.content.decode())
            for path in parser.paths:
                with self.subTest(url=url, asset=path):
                    self.assertIsNotNone(finders.find(path))
        self.assertEqual(self.client.post("/control/").status_code, 405)

    def test_logout_requires_post_and_login_uses_supplied_rizz_layout(self):
        self.client.force_login(self.user)
        self.client.get("/accounts/logout/")
        self.assertIn("_auth_user_id", self.client.session)
        self.client.post("/accounts/logout/")
        self.assertNotIn("_auth_user_id", self.client.session)
        response = self.client.get("/accounts/login/")
        self.assertTemplateUsed(response, "control/rizz/base.html")
        self.assertNotContains(response, "example@mail.com")
