import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.test import Client

from apps.accounts.models import UserSessionMeta
from apps.core.models import AuditEvent
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


@pytest.fixture
def support():
    user = User.objects.create_user("support@example.com", password=PASSWORD, is_staff=True)
    user.user_permissions.add(*Permission.objects.filter(codename__in=["view_user", "change_user"]))
    return User.objects.get(pk=user.pk)


@pytest.fixture
def ada():
    return User.objects.create_user("ada@example.com", password=PASSWORD, display_name="Ada")


def _status_url(user):
    return f"/control/users/{user.public_id}/status/"


def test_P2_T13_users_list_and_search(client, support, ada):
    sign_in_staff(client, support)
    page = client.get("/control/users/").content.decode()
    assert "ada@example.com" in page and "support@example.com" in page
    found = client.get("/control/users/?q=ADA").content.decode()
    assert _status_url(ada) in found and _status_url(support) not in found


def test_P2_T13_ban_signs_the_user_out_everywhere_and_blocks_sign_in(client, support, ada):
    ada_browser = Client()
    ada_browser.post("/accounts/login/", {"login": "ada@example.com", "password": PASSWORD})
    ada_browser.get("/")  # session meta recorded
    assert ada_browser.get("/accounts/email/").status_code == 200

    sign_in_staff(client, support)
    assert client.post(_status_url(ada), {}).status_code == 302  # unchecked toggle = ban
    ada.refresh_from_db()
    assert (ada.status, ada.is_active) == ("SUSPENDED", False)
    assert UserSessionMeta.objects.get(user=ada).revoked_at is not None
    assert ada_browser.get("/accounts/email/").status_code == 302  # signed out
    login = ada_browser.post("/accounts/login/", {"login": "ada@example.com", "password": PASSWORD})
    assert login["Location"] == "/accounts/inactive/"  # banned users cannot sign in
    assert ada_browser.get("/accounts/email/").status_code == 302
    assert AuditEvent.objects.filter(action="user.status_changed", target_public_id=ada.public_id).exists()

    client.post(_status_url(ada), {"active": "on"})
    ada.refresh_from_db()
    assert (ada.status, ada.is_active) == ("ACTIVE", True)
    assert ada_browser.get("/accounts/email/").status_code == 302  # reactivation does not revive old sessions


def test_P2_T13_staff_cannot_ban_themselves_or_a_superuser(client, support):
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, support)
    client.post(_status_url(support), {})
    client.post(_status_url(root), {})
    support.refresh_from_db()
    root.refresh_from_db()
    assert support.status == root.status == "ACTIVE"


def test_P2_T13_user_detail_shows_sessions_and_consents_and_revokes(client, ada):
    from apps.accounts import roles, services
    from apps.core.subjects import Subject

    services.sync_roles()
    services.set_consent_policy(purpose="TERMS", version="2026-10-01", actor=None)
    services.record_consent(
        subject=Subject("USER", ada.pk), purpose="TERMS", granted=True, policy_version="2026-10-01", source="WEB"
    )
    ada_browser = Client()
    ada_browser.post("/accounts/login/", {"login": "ada@example.com", "password": PASSWORD})
    ada_browser.get("/")
    staff = User.objects.create_user("support@example.com", password=PASSWORD, is_staff=True)
    staff.groups.add(Group.objects.get(name=roles.SUPPORT))
    sign_in_staff(client, User.objects.get(pk=staff.pk))

    page = client.get(f"/control/users/{ada.public_id}/").content.decode()
    assert "Terms of service" in page and "2026-10-01" in page and "Sign out everywhere" in page
    session = UserSessionMeta.objects.get(user=ada)
    client.post(f"/control/users/{ada.public_id}/sessions/revoke/", {"session": session.pk})
    assert ada_browser.get("/accounts/email/").status_code == 302  # signed out
    assert AuditEvent.objects.filter(action="session.revoked", target_public_id=ada.public_id).exists()


def test_P2_T13_roles_page_shows_the_matrix(client):
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, root)
    page = client.get("/control/settings/roles/").content.decode()
    assert "Billing Operator" in page and "Legal pages (terms, privacy)" in page and "Partly" in page


def test_P2_T13_users_screen_needs_permissions(client, ada):
    viewer = User.objects.create_user("viewer@example.com", password=PASSWORD, is_staff=True)
    viewer.user_permissions.add(Permission.objects.get(codename="view_user"))
    sign_in_staff(client, User.objects.get(pk=viewer.pk))
    assert client.get("/control/users/").status_code == 200
    assert client.post(_status_url(ada), {}).status_code == 403  # view-only staff cannot ban
    nobody = User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)
    sign_in_staff(client, nobody)
    assert client.get("/control/users/").status_code == 403
