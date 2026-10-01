import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission

from apps.accounts import roles, services
from apps.core.models import AuditEvent
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
NEW_PASSWORD = "Correct-Horse-Battery-9"  # noqa: S105 - test-only, passes the validators


@pytest.fixture
def root(client):
    services.sync_roles()
    user = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, user)
    return user


def test_P2_T10_signing_up_never_creates_an_admin(client):
    client.post(
        "/accounts/signup/",
        {"email": "eve@example.com", "password1": NEW_PASSWORD, "password2": NEW_PASSWORD, "is_staff": "on"},
    )
    eve = User.objects.get(email="eve@example.com")
    assert not eve.is_staff and not eve.is_superuser


def test_P2_T10_add_admin_with_roles(client, root):
    assert "Add admin" in client.get("/control/settings/admins/").content.decode()
    data = {"email": "ops@example.com", "display_name": "Ops", "roles": [roles.SUPPORT], "is_active": "on"}
    response = client.post("/control/settings/admins/new/", data | {"password": NEW_PASSWORD})
    assert response.status_code == 302
    ops = User.objects.get(email="ops@example.com")
    assert ops.is_staff and not ops.is_superuser and ops.check_password(NEW_PASSWORD)
    assert list(ops.groups.values_list("name", flat=True)) == [roles.SUPPORT]
    assert AuditEvent.objects.filter(action="staff.created", target_public_id=ops.public_id).exists()
    weak = client.post("/control/settings/admins/new/", data | {"email": "weak@example.com", "password": "123"})
    assert weak.status_code == 200 and not User.objects.filter(email="weak@example.com").exists()
    taken = client.post("/control/settings/admins/new/", data | {"password": NEW_PASSWORD})
    assert "already exists" in taken.content.decode()


def test_P2_T10_edit_admin_roles_status_and_password(client, root):
    ops = services.create_staff(
        email="ops@example.com",
        display_name="Ops",
        password=NEW_PASSWORD,
        roles=[roles.SUPPORT],
        is_superuser=False,
        actor=root,
    )
    url = f"/control/settings/admins/{ops.public_id}/edit/"
    assert client.get(url).status_code == 200
    data = {"display_name": "Operations", "roles": [roles.PRODUCT_ADMIN, roles.SUPPORT], "password": ""}
    assert client.post(url, data).status_code == 302  # is_active unchecked -> disabled
    ops.refresh_from_db()
    assert (ops.display_name, ops.is_active, ops.status) == ("Operations", False, "SUSPENDED")
    assert set(ops.groups.values_list("name", flat=True)) == {roles.PRODUCT_ADMIN, roles.SUPPORT}
    assert ops.check_password(NEW_PASSWORD)  # blank password kept
    client.post(url, data | {"is_active": "on", "password": NEW_PASSWORD + "!"})
    ops.refresh_from_db()
    assert ops.is_active and ops.check_password(NEW_PASSWORD + "!")


def test_P2_T10_delete_admin_but_never_yourself_or_the_last_superuser(client, root):
    ops = services.create_staff(
        email="ops@example.com", display_name="", password=NEW_PASSWORD, roles=[], is_superuser=False, actor=root
    )
    assert client.post(f"/control/settings/admins/{ops.public_id}/delete/").status_code == 302
    assert not User.objects.filter(pk=ops.pk).exists()
    assert AuditEvent.objects.filter(action="staff.deleted").count() == 1
    client.post(f"/control/settings/admins/{root.public_id}/delete/")
    assert User.objects.filter(pk=root.pk).exists()  # cannot delete yourself
    client.post(f"/control/settings/admins/{root.public_id}/edit/", {"roles": [], "is_active": "on"})
    root.refresh_from_db()
    assert root.is_superuser  # the last superuser cannot be demoted


def test_P2_T10_only_superusers_touch_superusers(client, root):
    manager = User.objects.create_user("manager@example.com", password=PASSWORD, is_staff=True)
    manager.groups.add(Group.objects.get(name=roles.SUPER_ADMIN))  # manage_staff, but not a superuser
    sign_in_staff(client, User.objects.get(pk=manager.pk))
    client.post(f"/control/settings/admins/{root.public_id}/delete/")
    assert User.objects.filter(pk=root.pk).exists()
    data = {"email": "x@example.com", "is_superuser": "on", "is_active": "on", "password": NEW_PASSWORD}
    client.post("/control/settings/admins/new/", data)
    assert not User.objects.filter(email="x@example.com").exists()


def test_P2_T10_support_cannot_ban_an_admin_from_the_users_screen(client, root):
    support = User.objects.create_user("support@example.com", password=PASSWORD, is_staff=True)
    support.groups.add(Group.objects.get(name=roles.SUPPORT))
    admin = User.objects.create_user("admin2@example.com", password=PASSWORD, is_staff=True)
    sign_in_staff(client, User.objects.get(pk=support.pk))
    client.post(f"/control/users/{admin.public_id}/status/", {})
    admin.refresh_from_db()
    assert admin.is_active


def test_P2_T10_admins_screen_needs_manage_staff(client):
    staff = User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)
    staff.user_permissions.add(Permission.objects.get(codename="change_user"))
    sign_in_staff(client, User.objects.get(pk=staff.pk))
    assert client.get("/control/settings/admins/").status_code == 403
    assert client.get("/control/settings/admins/new/").status_code == 403
