"""Founder 2026-10-03: the everyday console menu stays simple; setup pages live under "Advanced settings"."""

import pytest
from django.contrib.auth import get_user_model

from apps.control.navigation import ADVANCED, visible_nav
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db


def _names(groups):
    return {item.url_name for group in groups for item in group.items}


def test_setup_pages_move_to_advanced_and_open_there(client):
    admin = get_user_model().objects.create_superuser("root@example.com", password="x" * 12)
    everyday, setup = _names(visible_nav(admin)), _names(visible_nav(admin, advanced=True))
    assert not everyday & ADVANCED and setup == ADVANCED
    assert {"control:catalog_products", "control:asset_review", "control:plans"} <= everyday

    sign_in_staff(client, admin)
    page = client.get("/control/").content.decode()
    assert 'id="advanced-menu"' in page and 'collapse show" id="advanced-menu"' not in page
    assert 'collapse show" id="advanced-menu"' in client.get("/control/settings/gpu/").content.decode()
