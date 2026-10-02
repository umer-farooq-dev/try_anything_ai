"""P4-T09: Catalog → Home page (homepage_config) and Reports → Affiliate clicks."""

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.affiliate.models import AffiliateClick
from apps.catalog import selectors
from apps.catalog.models import Offer
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.core.models import AuditEvent
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()


def _staff(client, role):
    user = User.objects.create_user("staff@example.com", password="x" * 12, is_staff=True)
    user.groups.add(Group.objects.get(name=role))
    sign_in_staff(client, User.objects.get(pk=user.pk))
    return user


def _form(**extra):
    return {"show_categories": "on", "show_new_arrivals": "on", "new_arrivals_count": "2", "hero_product": ""} | extra


def test_P4_T09_product_admin_edits_the_home_page(client, catalog):  # noqa: F811
    _staff(client, "Product Admin")
    banner = {
        "banner_0_title": "Eid edit",
        "banner_0_link": "/brands/ray-ban/",
        "banner_0_image_url": "https://x.example/a.jpg",
    }
    response = client.post("/control/catalog/home/", _form(hero_product=catalog["holbrook"].slug, **banner))
    assert response.status_code == 302
    home = selectors.home()
    assert home["featured_brands"] == [] and len(home["new_arrivals"]) <= 2 and home["hero"] == catalog["holbrook"]
    assert home["banners"][0]["title"] == "Eid edit"
    assert AuditEvent.objects.filter(action="homepage.updated").exists()
    page = client.get("/").content.decode()
    assert "Eid edit" in page and "Featured brands" not in page


def test_P4_T09_unsafe_banner_links_are_refused(client, catalog):  # noqa: F811
    _staff(client, "Product Admin")
    page = client.post("/control/catalog/home/", _form(banner_0_title="x", banner_0_link="javascript:alert(1)"))
    assert page.status_code == 200 and "must be a site path" in page.content.decode()
    assert selectors.homepage_config()["banners"] == []


def test_P4_T09_click_report_counts_per_brand_and_domain(client, catalog):  # noqa: F811
    offer = Offer.objects.get(variant__product=catalog["aviator"])
    for n in range(3):
        AffiliateClick.objects.create(
            offer=offer, token_id=f"t{n}", subject_hash=f"s{n % 2}", destination_domain="shop.example"
        )
    _staff(client, "Product Admin")
    assert client.get("/control/reports/affiliate-clicks/").status_code == 403
    client.logout()
    User.objects.all().delete()
    _staff(client, "Partner Manager")
    page = client.get("/control/reports/affiliate-clicks/?days=7").content.decode()
    assert "shop.example" in page and "Ray-Ban" in page
