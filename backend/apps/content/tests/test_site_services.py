import pytest

from apps.content import site_services
from apps.content.models import NavigationMenu, PageLayout, SiteIdentity
from apps.core.exceptions import DomainError

pytestmark = pytest.mark.django_db


def test_F1_control_services_increment_identity_version():
    row = site_services.save_identity(site_name="TryAnything AI", tagline="Live try-on")
    assert row.pk == 1 and row.content_version == 2
    assert SiteIdentity.objects.get(pk=1).tagline == "Live try-on"


def test_F1_control_services_publish_valid_json_and_reject_objects():
    row = site_services.save_navigation(location="header", version=1, items_json='[{"label":"Try on"}]', publish=True)
    assert row.status == "PUBLISHED" and NavigationMenu.objects.get(pk=row.pk).items[0]["label"] == "Try on"
    with pytest.raises(DomainError):
        site_services.save_layout(slug="home", version=1, sections_json='{"type":"hero"}', publish=True)

