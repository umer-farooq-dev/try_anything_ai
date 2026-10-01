import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.accounts import roles
from apps.accounts import selectors as accounts_selectors
from apps.accounts import services as accounts_services
from apps.content.models import ContentPage, EmailTemplate
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


def _staff(client, role, email="staff@example.com"):
    accounts_services.sync_roles()
    user = User.objects.create_user(email, password=PASSWORD, is_staff=True)
    user.groups.add(Group.objects.get(name=role))
    sign_in_staff(client, User.objects.get(pk=user.pk))
    return user


def test_P2_T15_legal_pages_need_super_admin_and_set_the_consent_version(client):
    _staff(client, roles.PRODUCT_ADMIN)
    legal = {"action": "save", "slug": "terms", "kind": "LEGAL", "title": "Terms", "body": "…", "policy_version": "v1"}
    assert client.post("/control/content/pages/new/", legal).status_code == 403
    _staff(client, roles.SUPER_ADMIN, email="root@example.com")
    client.post("/control/content/pages/new/", legal)
    page = ContentPage.objects.get(slug="terms")
    client.post("/control/content/pages/terms/", {"action": "publish"})
    page.refresh_from_db()
    assert page.status == "PUBLISHED"
    assert accounts_selectors.consent_policies()["TERMS"] == "v1"  # consent is asked against the published terms


def test_P2_T15_product_admin_edits_info_pages_and_emails(client):
    _staff(client, roles.PRODUCT_ADMIN)
    info = {"action": "save", "slug": "faq", "kind": "INFO", "title": "FAQ", "body": "Questions"}
    assert client.post("/control/content/pages/new/", info).status_code == 302
    assert ContentPage.objects.filter(slug="faq").exists()
    url = "/control/content/emails/account.password_reset/"
    client.post(url, {"action": "save", "subject": "Reset it", "body": "Hi {name}: {link}"})
    assert EmailTemplate.objects.get(key="account.password_reset").subject == "Reset it"
