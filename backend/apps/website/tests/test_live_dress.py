"""P13-T01 live dress try-on prototype (ADR-032): staff only, clothing only, the page carries the pose model and
the fit numbers; no camera picture goes anywhere (the page has no upload)."""

import pytest
from django.contrib.auth import get_user_model

from apps.catalog.models import Category
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture

pytestmark = pytest.mark.django_db


def test_P13_T01_live_dress_page_is_staff_only_and_for_clothing(client, catalog):  # noqa: F811
    product = catalog["aviator"]
    Category.objects.filter(pk=catalog["sunglasses"].pk).update(garment_type="TOP")
    url = f"/p/{product.slug}/dress/"
    assert client.get(url)["Location"].startswith("/accounts/login/?next=")
    client.force_login(get_user_model().objects.create_user(email="staff@example.com", password="x", is_staff=True))
    page = client.get(url).content.decode()
    assert "data-dress-begin" in page and "pose_landmarker_lite.task" in page and '"width": 1.05' in page
    assert "/tryon/uploads" not in page
    Category.objects.filter(pk=catalog["sunglasses"].pk).update(garment_type="NONE")
    assert client.get(url).status_code == 404
