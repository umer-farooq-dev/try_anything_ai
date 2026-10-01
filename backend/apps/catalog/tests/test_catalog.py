from decimal import Decimal

import pytest
from django.db import IntegrityError
from django.utils import timezone

from apps.catalog import selectors, services
from apps.catalog.models import Brand, Category, Product
from apps.core.exceptions import DomainError, InvalidStateTransition
from apps.core.models import AuditEvent

pytestmark = pytest.mark.django_db


def _brand(name="Ray-Ban", **extra) -> Brand:
    fields = {"name": name, "slug": "", "country": "", "tier": "PREMIUM", "status": "ACTIVE"}
    fields |= {"is_featured": False, "featured_rank": None, "description": ""} | extra
    return services.save_brand(**fields)


def _category(name, parent=None, **extra) -> Category:
    fields = {"name": name, "slug": "", "parent": parent, "kind": "GLASSES", "garment_type": "NONE"}
    fields |= {"default_tryon_mode": "LIVE_3D", "sort_order": 0, "is_active": True} | extra
    return services.save_category(**fields)


def _product(brand, category, title="Aviator Classic") -> Product:
    product = Product(brand=brand, category=category, title=title, first_seen_at=timezone.now())
    product.public_id = "prd_01JABCDEFGHJKMNPQRSTVWXYZ9"
    product.slug = services.product_slug(brand.slug, title, product.public_id)
    product.save()
    return product


def test_P3_T01_brand_slug_country_and_status_rules():
    brand = _brand(country="it")
    assert (brand.slug, brand.country, brand.public_id[:4]) == ("ray-ban", "IT", "brd_")
    with pytest.raises(DomainError) as taken:
        _brand(name="Ray Ban")  # same slug
    assert taken.value.code == "ALREADY_EXISTS"
    with pytest.raises(DomainError):
        _brand(name="Other", country="ZZ")
    with pytest.raises(DomainError):
        _brand(name="Other", status="TAKEN_DOWN")  # only the takedown flow sets it
    assert AuditEvent.objects.filter(action="brand.saved", target_public_id=brand.public_id).exists()


def test_P3_T01_category_paths_follow_renames_and_moves():
    glasses = _category("Eyewear")
    sun = _category("Sunglasses", glasses)
    aviators = _category("Aviators", sun)
    assert aviators.path == "eyewear/sunglasses/aviators"
    services.save_category(
        name="Shades", slug="shades", parent=glasses, kind="SUNGLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True, category=sun,
    )  # fmt: skip
    aviators.refresh_from_db()
    assert aviators.path == "eyewear/shades/aviators"  # descendants follow
    with pytest.raises(DomainError):  # cannot move under its own child
        services.save_category(
            name="Eyewear", slug="eyewear", parent=aviators, kind="GLASSES", garment_type="NONE",
            default_tryon_mode="NONE", sort_order=0, is_active=True, category=glasses,
        )  # fmt: skip
    with pytest.raises(DomainError):
        _category("Aviators", sun)  # same slug in the same parent
    assert [row.indent for row in selectors.console_categories()] == ["", "— ", "— — "]


def test_P3_T01_product_slug_has_brand_title_and_ulid_tail():
    brand, category = _brand(), _category("Eyewear")
    assert _product(brand, category).slug == "ray-ban-aviator-classic-vwxyz9"
    assert services.product_slug("ray-ban", "Aviator Classic", "prd_01JABCDEFGHJKMNPQRSTVWXYZ9") == (
        "ray-ban-aviator-classic-vwxyz9"
    )
    long = services.product_slug("b", "x" * 400, "prd_01JABCDEFGHJKMNPQRSTVWXYZ9")
    assert len(long) <= 300 and long.endswith("-vwxyz9")


def test_P3_T01_product_states_follow_docs06():
    product = _product(_brand(), _category("Eyewear"))
    with pytest.raises(InvalidStateTransition):
        services.transition_product(product=product, to="PUBLISHED")  # IMPORTED cannot jump to PUBLISHED
    services.transition_product(product=product, to="REVIEW", reason="missing price")
    with pytest.raises(DomainError):
        services.staff_transition_product(product=product, to="STALE", actor=None)  # automatic only
    services.staff_transition_product(product=product, to="PUBLISHED", actor=None)
    product.refresh_from_db()
    assert product.status == "PUBLISHED" and product.published_at is not None
    assert AuditEvent.objects.filter(action="product.published", target_public_id=product.public_id).exists()


def test_P3_T01_constraints_hold_in_the_database():
    product = _product(_brand(), _category("Eyewear"))
    product.quality_score = 101
    with pytest.raises(IntegrityError):
        product.save()


def test_P3_T01_site_settings_validation():
    row = selectors.site_settings()
    assert (row.new_arrival_days, row.publish_min_quality, row.refund_approval_threshold_currency) == (30, 70, "USD")
    with pytest.raises(DomainError):
        services.save_site_settings(
            new_arrival_days=30, publish_min_quality=101, past_due_grace_days=3,
            refund_approval_threshold_amount=Decimal(100), refund_approval_threshold_currency="USD", actor=None,
        )  # fmt: skip
    with pytest.raises(DomainError):
        services.save_site_settings(
            new_arrival_days=30, publish_min_quality=70, past_due_grace_days=3,
            refund_approval_threshold_amount=Decimal(100), refund_approval_threshold_currency="XXX", actor=None,
        )  # fmt: skip
    services.save_site_settings(
        new_arrival_days=14, publish_min_quality=60, past_due_grace_days=5,
        refund_approval_threshold_amount=Decimal("250.00"), refund_approval_threshold_currency="usd", actor=None,
    )  # fmt: skip
    row = selectors.site_settings()
    assert (row.new_arrival_days, row.publish_min_quality, row.refund_approval_threshold_amount) == (
        14, 60, Decimal("250.00"),
    )  # fmt: skip
