from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.utils import timezone

from apps.accounts import roles, services
from apps.catalog import services as catalog_services
from apps.catalog.models import Brand, Category, Offer, Product, ProductMedia, Variant
from apps.catalog.selectors import site_settings
from apps.ingestion.models import MerchantSource
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
CATALOG = "/control/catalog"


@pytest.fixture
def product_admin(client):
    services.sync_roles()
    user = User.objects.create_user("pa@example.com", password=PASSWORD, is_staff=True)
    user.groups.add(Group.objects.get(name=roles.PRODUCT_ADMIN))
    sign_in_staff(client, User.objects.get(pk=user.pk))
    return user


def _brand_data(**extra):
    return {"name": "Ray-Ban", "slug": "", "country": "it", "tier": "PREMIUM", "status": "ACTIVE"} | extra


def test_P3_T01_brand_and_category_screens(client, product_admin):
    response = client.post(f"{CATALOG}/brands/new/", _brand_data())
    brand = Brand.objects.get()
    assert response["Location"] == f"{CATALOG}/brands/{brand.public_id}/" and brand.country == "IT"
    assert "Ray-Ban" in client.get(f"{CATALOG}/brands/").content.decode()
    taken = client.post(f"{CATALOG}/brands/new/", _brand_data(name="Ray Ban"))
    assert "already used" in taken.content.decode()

    data: dict[str, object] = {"name": "Eyewear", "slug": "", "parent": "", "kind": "GLASSES", "garment_type": "NONE"}
    data |= {"default_tryon_mode": "LIVE_3D", "sort_order": 0, "is_active": "on"}
    client.post(f"{CATALOG}/categories/new/", data)
    eyewear = Category.objects.get()
    client.post(f"{CATALOG}/categories/new/", data | {"name": "Sunglasses", "parent": eyewear.public_id})
    page = client.get(f"{CATALOG}/categories/").content.decode()
    assert "eyewear/sunglasses" in page and "Glasses" in page  # kind label from catalog.kind.GLASSES


def test_P3_T01_product_detail_edit_and_staff_review(client, product_admin):
    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    eyewear = catalog_services.save_category(
        name="Eyewear", slug="", parent=None, kind="GLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True,
    )  # fmt: skip
    source = MerchantSource.objects.create(brand=brand, name="Ray-Ban EU", type="BRAND_API", base_url="https://x.test")
    product = Product.objects.create(
        brand=brand, category=eyewear, title="Aviator", slug="ray-ban-aviator-abc123",
        first_seen_at=timezone.now(), status="REVIEW", unpublished_reasons=["LOW_QUALITY"],
    )  # fmt: skip
    variant = Variant.objects.create(product=product, source=source, source_variant_id="RB3025", sku="RB3025-001")
    Offer.objects.create(
        variant=variant, source=source, amount=Decimal("153.00"), currency="EUR",
        product_url="https://x.test/rb3025", checked_at=timezone.now(),
    )  # fmt: skip
    ProductMedia.objects.create(product=product, source_url="https://x.test/a.jpg", sha256="a" * 64, width=1200)
    url = f"{CATALOG}/products/{product.public_id}/"
    page = client.get(url).content.decode()
    assert "RB3025-001" in page and "153.00 EUR" in page and "Low Quality" in page and "Approve and publish" in page

    client.post(url, {"action": "edit", "title": "Aviator Classic", "description": "Metal", "gender": "UNISEX",
                      "season": "SS26", "category": eyewear.public_id})  # fmt: skip
    client.post(url, {"action": "status", "to": "PUBLISHED", "reason": "checked"})
    product.refresh_from_db()
    assert (product.title, product.status, product.unpublished_reasons) == ("Aviator Classic", "PUBLISHED", [])
    client.post(url, {"action": "status", "to": "IMPORTED"})  # not a staff move
    product.refresh_from_db()
    assert product.status == "PUBLISHED"

    image = product.media.get()
    assert "Automatic" in page and "Clean Product" in page  # P3-T09: classifier result, editable by staff
    client.post(url, {"action": "image_class", "media": image.public_id, "image_class": "ON_MODEL"})
    image.refresh_from_db()
    assert (image.image_class, image.image_class_manual) == ("ON_MODEL", True)
    assert "Set by staff" in client.get(url).content.decode()
    assert (
        client.post(url, {"action": "image_class", "media": "med_unknown", "image_class": "DETAIL"}).status_code == 404
    )


def test_P3_T01_site_settings_are_super_admin_only(client, product_admin):
    assert client.get("/control/settings/site/").status_code == 403
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, root)
    client.post("/control/settings/site/", {
        "new_arrival_days": 14, "publish_min_quality": 65, "past_due_grace_days": 3, "renewal_reminder_days": 3,
        "refund_approval_threshold_amount": "120.00", "refund_approval_threshold_currency": "USD",
    })  # fmt: skip
    assert (site_settings().new_arrival_days, site_settings().publish_min_quality) == (14, 65)


def test_P3_T12_brand_page_hides_a_category_from_the_public_brand_page(client, product_admin):
    from apps.catalog.models import BrandCategory

    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    eyewear = catalog_services.save_category(
        name="Eyewear", slug="", parent=None, kind="GLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True,
    )  # fmt: skip
    Product.objects.create(brand=brand, category=eyewear, title="Aviator", slug="rb-aviator-1",
                           first_seen_at=timezone.now(), status="PUBLISHED")  # fmt: skip
    url = f"{CATALOG}/brands/{brand.public_id}/"
    assert "Categories on the brand page" in client.get(url).content.decode()
    client.post(f"{url}categories/", {"category": eyewear.public_id, "sort_order": "2"})  # switch left off
    row = BrandCategory.objects.get()
    assert (row.is_visible, row.sort_order) == (False, 2)


def test_P3_T14_console_translation_tab(client, product_admin):
    from apps.catalog.models import ProductTranslation
    from apps.localization import services as l10n_services
    from apps.localization.models import Language

    Language.objects.create(code="fr", name="French", native_name="Français")
    l10n_services.invalidate_cache()
    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    eyewear = catalog_services.save_category(
        name="Eyewear", slug="", parent=None, kind="GLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True,
    )  # fmt: skip
    product = Product.objects.create(brand=brand, category=eyewear, title="Aviator", slug="rb-aviator-2",
                                     first_seen_at=timezone.now(), status="PUBLISHED")  # fmt: skip
    assert "Translations" in client.get(f"{CATALOG}/products/{product.public_id}/?lang=fr").content.decode()
    client.post(f"{CATALOG}/product/{product.public_id}/translation/",
                {"lang": "fr", "title": "Aviateur", "description": "", "publish": "1"})  # fmt: skip
    row = ProductTranslation.objects.get()
    assert (row.title, row.status, row.origin) == ("Aviateur", "PUBLISHED", "MANUAL")


def test_P3_T17_duplicates_screen_merges(client, product_admin):
    from apps.catalog.models import DuplicateCandidate

    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    eyewear = catalog_services.save_category(
        name="Eyewear", slug="", parent=None, kind="GLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True,
    )  # fmt: skip
    first, second = (
        Product.objects.create(brand=brand, category=eyewear, title=title, slug=f"rb-{title.lower()}",
                               first_seen_at=timezone.now(), status="PUBLISHED")
        for title in ("Aviator", "Aviator Copy")
    )  # fmt: skip
    candidate = DuplicateCandidate.objects.create(primary_product=first, duplicate_product=second, reason="SAME_SKU")
    page = client.get(f"{CATALOG}/duplicates/").content.decode()
    assert "Aviator Copy" in page and "Same Sku" in page
    client.post(f"{CATALOG}/duplicates/{candidate.pk}/", {"action": "keep_duplicate"})
    first.refresh_from_db()
    assert (first.status, first.merged_into) == ("ARCHIVED", second)
