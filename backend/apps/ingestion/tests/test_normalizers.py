from datetime import UTC, datetime
from decimal import Decimal

import pytest

from apps.catalog import services as catalog_services
from apps.catalog.enums import DimensionKey
from apps.ingestion import normalizers, services
from apps.ingestion.normalizers import NormalizationError
from apps.ingestion.schemas import RawProductItem
from apps.localization.models import Currency

pytestmark = pytest.mark.django_db


@pytest.fixture
def source():
    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    source = services.save_source(
        brand=brand, name="Ray-Ban EU", type="BRAND_API", base_url="https://www.ray-ban.example",
        allowed_domains=["ray-ban.example"], spider_name="", adapter="google_feed", js_rendered_patterns=[],
        schedule={"price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7},
        max_concurrency=1, download_delay_s=Decimal(2), stale_after_hours=48,
        price_change_alert_percent=Decimal(50), catalog_drop_alert_percent=Decimal(30),
        content_language="en", ship_scope="WORLDWIDE", ship_countries=[],
    )  # fmt: skip
    sunglasses = catalog_services.save_category(
        name="Sunglasses", slug="", parent=None, kind="SUNGLASSES", garment_type="NONE",
        default_tryon_mode="LIVE_3D", sort_order=0, is_active=True,
    )  # fmt: skip
    services.save_category_mapping(source=source, source_category="Women > Sunglasses", category=sunglasses, actor=None)
    Currency.objects.create(code="EUR", name="Euro", symbol="€", symbol_position="AFTER")
    return source


def _raw(**extra) -> RawProductItem:
    data = {
        "source_product_id": "RB3025", "source_variant_id": "RB3025-001-58",
        "url": "https://www.ray-ban.example/rb3025", "title": "  Aviator <b>Classic</b> ",
        "description": "<p>Metal frame.</p><p>Size 58□14-135</p>", "category_path_raw": "women/sunglasses",
        "color_raw": "Gold / Green", "size_raw": "58", "gtin": "8053672 000 014", "price": "1.299,00 €",
        "currency": "", "compare_at_price": "1.499,00 €", "image_urls": ["https://cdn.example/a.jpg", "ftp://x/b.jpg",
        "https://cdn.example/a.jpg"], "affiliate_url": "https://evil.example/r", "fetched_at": datetime.now(UTC),
    }  # fmt: skip
    return RawProductItem.model_validate(data | extra)


def test_P3_T03_eyewear_size_text_gives_lens_bridge_temple():
    assert normalizers.eyewear_measurements("52□18-145") == {
        "LENS_WIDTH_MM": Decimal("52.00"), "BRIDGE_MM": Decimal("18.00"), "TEMPLE_MM": Decimal("145.00"),
    }  # fmt: skip
    assert normalizers.eyewear_measurements("Size 54[]20 140") == {
        "LENS_WIDTH_MM": Decimal("54.00"), "BRIDGE_MM": Decimal("20.00"), "TEMPLE_MM": Decimal("140.00"),
    }  # fmt: skip
    assert normalizers.eyewear_measurements("Order 12-34-567") == {}  # out of eyewear ranges


@pytest.mark.parametrize(
    ("raw", "family"),
    [("Noir mat", "BLACK"), ("Rose Gold", "GOLD"), ("khaki green", "GREEN"), ("Black/White", "MULTI"),
     ("Havana", "BROWN"), ("Gris anthracite", "GREY"), ("Bleu marine", "BLUE"), ("Brandy", "OTHER"), ("", "OTHER")],
)  # fmt: skip
def test_P3_T03_colour_family(raw, family):
    assert normalizers.color_family(raw) == family


def test_P3_T03_size_gender_and_dimensions():
    assert [normalizers.size_label(x) for x in ("m", " 2XL", "one size", "Taille unique", "42")] == [
        "M", "XXL", "ONE SIZE", "ONE SIZE", "42",
    ]  # fmt: skip
    assert [normalizers.gender(x) for x in ("Damen", "Herren", "Kids > Girls", "", "Unisex")] == [
        "WOMEN", "MEN", "KIDS", "UNISEX", "UNISEX",
    ]  # fmt: skip
    found = normalizers.dimensions({"Case diameter": "4 cm", "Lug width": "20mm", "Strap width": '0.8"'})
    assert found == {"CASE_DIAMETER_MM": Decimal("40.00"), "LUG_WIDTH_MM": Decimal("20.00"),
                     "STRAP_WIDTH_MM": Decimal("20.32")}  # fmt: skip


def test_P3_T03_normalize_a_full_item(source):
    item = normalizers.normalize(source=source, raw=_raw())
    assert (item.title, item.description) == ("Aviator Classic", "Metal frame.\nSize 58□14-135")
    assert (item.amount, item.currency, item.compare_at_amount) == (Decimal("1299.00"), "EUR", Decimal("1499.00"))
    assert (item.category_path, item.gender, item.color_family) == ("sunglasses", "WOMEN", "MULTI")
    assert item.gtin == "8053672000014" and item.affiliate_url == ""  # outside the allowed domains
    assert item.image_urls == ["https://cdn.example/a.jpg"]
    assert item.dimensions[DimensionKey.TEMPLE_MM] == Decimal("135.00")


@pytest.mark.parametrize(
    ("extra", "reason"),
    [
        ({"price": None}, "MISSING_PRICE"),
        ({"price": "12.00", "currency": "XYZ"}, "UNKNOWN_CURRENCY"),
        ({"category_path_raw": "Men > Watches"}, "UNKNOWN_CATEGORY"),
        ({"url": "https://other-shop.example/rb3025"}, "BAD_URL"),
        ({"title": "<p> </p>"}, "SCHEMA_INVALID"),
    ],
)
def test_P3_T03_bad_items_name_their_dead_letter_reason(source, extra, reason):
    with pytest.raises(NormalizationError) as error:
        normalizers.normalize(source=source, raw=_raw(**extra))
    assert error.value.reason_code == reason
