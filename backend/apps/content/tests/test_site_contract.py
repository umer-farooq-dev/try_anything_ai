import pytest

from apps.content.models import NavigationMenu, PageLayout, SiteIdentity

pytestmark = pytest.mark.django_db


def test_F1_site_config_is_single_published_contract(client):
    SiteIdentity.objects.create(pk=1, site_name="Demo Brand", tagline="Try it live", theme_key="editorial-tech-luxe")

    response = client.get("/api/v1/site/config")

    assert response.status_code == 200
    assert response.json()["site"] == {
        "name": "Demo Brand",
        "tagline": "Try it live",
        "logo_url": "",
        "favicon_url": "",
    }
    assert response.json()["theme"]["key"] == "editorial-tech-luxe"
    assert response["ETag"]
    assert client.get("/api/v1/site/config", HTTP_IF_NONE_MATCH=response["ETag"]).status_code == 304


def test_F1_navigation_returns_only_published_latest_version(client):
    NavigationMenu.objects.create(location="header", version=1, status="DRAFT", items=[{"label": "Old"}])
    NavigationMenu.objects.create(location="header", version=2, status="PUBLISHED", items=[{"label": "Try On"}])

    response = client.get("/api/v1/site/navigation?location=header")

    assert response.status_code == 200
    assert response.json()["version"] == 2
    assert response.json()["items"] == [{"label": "Try On"}]


def test_F1_page_layout_is_published_and_versioned(client):
    PageLayout.objects.create(slug="home", version=1, status="PUBLISHED", sections=[{"type": "hero"}])

    response = client.get("/api/v1/site/pages/home/layout")

    assert response.status_code == 200
    assert response.json()["sections"] == [{"type": "hero"}]
    assert client.get("/api/v1/site/pages/missing/layout").status_code == 404
