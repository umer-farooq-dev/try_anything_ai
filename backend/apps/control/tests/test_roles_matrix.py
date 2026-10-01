"""docs/09 §3: every role × every console action is allowed exactly per the matrix (P2-T10 acceptance)."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.accounts import roles, services
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
ALL = {
    roles.SUPPORT,
    roles.PRODUCT_ADMIN,
    roles.ASSET_REVIEWER,
    roles.BILLING_OPERATOR,
    roles.PARTNER_MANAGER,
    roles.SUPER_ADMIN,
}

# (method, url, roles allowed); `{target}` is a customer's public id.
ACTIONS = [
    ("get", "/control/", ALL),
    ("get", "/control/status/", ALL),
    ("get", "/control/activity/", {roles.SUPER_ADMIN}),
    ("get", "/control/users/", {roles.SUPPORT, roles.BILLING_OPERATOR, roles.SUPER_ADMIN}),
    ("post", "/control/users/{target}/status/", {roles.SUPPORT, roles.SUPER_ADMIN}),
    ("get", "/control/users/{target}/", {roles.SUPPORT, roles.BILLING_OPERATOR, roles.SUPER_ADMIN}),
    ("post", "/control/users/{target}/sessions/revoke/", {roles.SUPPORT, roles.SUPER_ADMIN}),
    ("get", "/control/settings/roles/", {roles.SUPER_ADMIN}),
    ("get", "/control/localization/languages/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/localization/translations/en/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/localization/review/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("post", "/control/localization/review/en/translate/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/settings/machine-translation/", {roles.SUPER_ADMIN}),
    ("get", "/control/catalog/products/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/catalog/brands/", {roles.PRODUCT_ADMIN, roles.PARTNER_MANAGER, roles.SUPER_ADMIN}),  # takedown
    ("get", "/control/catalog/brands/new/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/catalog/categories/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/catalog/categories/new/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/settings/site/", {roles.SUPER_ADMIN}),
    ("get", "/control/sources/", {roles.PRODUCT_ADMIN, roles.PARTNER_MANAGER, roles.SUPER_ADMIN}),
    ("get", "/control/sources/new/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/sources/runs/", {roles.PRODUCT_ADMIN, roles.PARTNER_MANAGER, roles.SUPER_ADMIN}),
    ("get", "/control/sources/health/", {roles.PRODUCT_ADMIN, roles.PARTNER_MANAGER, roles.SUPER_ADMIN}),
    ("get", "/control/sources/dead-letters/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/localization/countries/", {roles.PRODUCT_ADMIN, roles.SUPER_ADMIN}),
    ("get", "/control/localization/currencies/", {roles.BILLING_OPERATOR, roles.SUPER_ADMIN}),
    ("get", "/control/localization/rates/", {roles.BILLING_OPERATOR, roles.SUPER_ADMIN}),
    ("get", "/control/localization/defaults/", {roles.SUPER_ADMIN}),
    ("get", "/control/settings/admins/", {roles.SUPER_ADMIN}),
    ("get", "/control/settings/admins/new/", {roles.SUPER_ADMIN}),
    ("get", "/control/settings/login-providers/", {roles.SUPER_ADMIN}),
    ("get", "/control/settings/consent-policies/", {roles.SUPER_ADMIN}),
    ("post", "/control/settings/consent-policies/", {roles.SUPER_ADMIN}),
    ("get", "/control/settings/bot-protection/", {roles.SUPER_ADMIN}),
]


def test_P2_T10_role_groups_are_seeded_idempotently():
    services.sync_roles()
    services.sync_roles()
    assert set(Group.objects.values_list("name", flat=True)) >= ALL
    super_admin = Group.objects.get(name=roles.SUPER_ADMIN)
    assert super_admin.permissions.filter(codename="change_loginproviderconfig").exists()
    assert not Group.objects.get(name=roles.PRODUCT_ADMIN).permissions.filter(codename="change_user").exists()


@pytest.mark.parametrize("role", sorted(ALL))
@pytest.mark.parametrize(("method", "url", "allowed"), ACTIONS, ids=[f"{m} {u}" for m, u, _ in ACTIONS])
def test_P2_T10_console_actions_follow_the_matrix(client, role, method, url, allowed):
    services.sync_roles()
    member = User.objects.create_user(f"{role.replace(' ', '').lower()}@example.com", password=PASSWORD, is_staff=True)
    member.groups.add(Group.objects.get(name=role))
    target = User.objects.create_user("customer@example.com", password=PASSWORD)
    sign_in_staff(client, User.objects.get(pk=member.pk))
    data = {"purpose": "TERMS", "version": "2026-10-01"} if "consent" in url else {}
    response = getattr(client, method)(url.format(target=target.public_id), data)
    if role in allowed:
        assert response.status_code in (200, 302), response.status_code
    else:
        assert response.status_code == 403
