from decimal import Decimal

from apps.catalog import services as catalog_services
from apps.ingestion import services
from apps.localization.models import Currency


def approve_source(source):
    """Policy facts allowing products and images, then a Super Admin approval → ACTIVE."""
    facts = {name: "" for name in services.POLICY_FACTS} | {
        "catalog_display_allowed": True,
        "media_display_allowed": True,
    }
    services.save_policy(source=source, facts=facts, actor=None)
    services.move_source(source=source, to="POLICY_REVIEW", actor=None)
    services.approve_policy(source=source, expires_at=None, actor=None)
    source.refresh_from_db()


def make_feed_source():
    """An active Google-feed source for Ray-Ban, mapped to `sunglasses`, policy approved, EUR available."""
    brand = catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip
    source = services.save_source(
        brand=brand, name="Ray-Ban feed", type="AFFILIATE_FEED", base_url="https://feeds.network.example/rb.xml",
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
    approve_source(source)
    return source
