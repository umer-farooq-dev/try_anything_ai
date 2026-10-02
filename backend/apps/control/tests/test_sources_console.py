import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group

from apps.accounts import roles, services
from apps.catalog import services as catalog_services
from apps.ingestion.models import CategoryMapping, DeadLetterRecord, ImportRun, MerchantSource
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


def _member(client, role):
    services.sync_roles()
    user = User.objects.create_user(f"{role.replace(' ', '').lower()}@example.com", password=PASSWORD, is_staff=True)
    user.groups.add(Group.objects.get(name=role))
    sign_in_staff(client, User.objects.get(pk=user.pk))
    return user


def _form(brand, **extra):
    data = {
        "brand": brand.public_id, "name": "Ray-Ban feed", "type": "AFFILIATE_FEED",
        "base_url": "https://feed.example.com/rb.xml", "allowed_domains": "", "spider_name": "",
        "adapter": "google_feed",
        "js_rendered_patterns": "", "price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7,
        "max_concurrency": 1, "download_delay_s": "2.0", "stale_after_hours": 48,
        "price_change_alert_percent": 50, "catalog_drop_alert_percent": 30, "content_language": "en",
        "ship_scope": "LISTED", "ship_countries": "DE, FR",
    }  # fmt: skip
    return data | extra


@pytest.fixture
def brand():
    return catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip


def test_P3_T02_product_admin_creates_a_source_and_fills_its_policy(client, brand):
    _member(client, roles.PRODUCT_ADMIN)
    too_fast = client.post("/control/sources/new/", _form(brand, price_minutes=5))
    assert "below the allowed minimum" in too_fast.content.decode()
    client.post("/control/sources/new/", _form(brand))
    source = MerchantSource.objects.get()
    assert source.ship_countries == ["DE", "FR"]
    url = f"/control/sources/{source.public_id}/"
    client.post(f"{url}policy/", {"catalog_display_allowed": "on", "terms_url": "https://example.com/terms"})
    client.post(f"{url}move/", {"to": "POLICY_REVIEW"})
    page = client.get(url).content.decode()
    assert "Policy Review" in page and "Not approved" in page and "Approve policy" not in page  # Super Admin only
    assert client.post(f"{url}policy/approve/", {}).status_code == 403

    eyewear = catalog_services.save_category(
        name="Eyewear", slug="", parent=None, kind="GLASSES", garment_type="NONE",
        default_tryon_mode="NONE", sort_order=0, is_active=True,
    )  # fmt: skip
    client.post(f"{url}mappings/", {"source_category": "Women > Sunglasses", "category": eyewear.public_id})
    assert CategoryMapping.objects.get().category == eyewear


def test_P3_T02_super_admin_approves_and_the_source_becomes_active(client, brand):
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, root)
    client.post("/control/sources/new/", _form(brand))
    source = MerchantSource.objects.get()
    url = f"/control/sources/{source.public_id}/"
    client.post(f"{url}policy/", {"catalog_display_allowed": "on"})
    client.post(f"{url}move/", {"to": "POLICY_REVIEW"})
    client.post(f"{url}policy/approve/", {"expires_at": "2099-12-31"})
    source.refresh_from_db()
    assert source.status == "ACTIVE" and source.policy.approved_by == root
    assert "Approved by root@example.com" in client.get(url).content.decode()


def test_P3_T02_runs_and_dead_letter_queue(client, brand):
    _member(client, roles.PRODUCT_ADMIN)
    client.post("/control/sources/new/", _form(brand))
    source = MerchantSource.objects.get()
    run = ImportRun.objects.create(source=source, kind="FULL", status="PARTIAL", counts={"created": 3})
    record = DeadLetterRecord.objects.create(source=source, run=run, reason_code="MISSING_PRICE", detail="RB3025")
    assert run.public_id in client.get("/control/sources/runs/").content.decode()
    assert "Missing Price" in client.get(f"/control/sources/runs/{run.public_id}/").content.decode()
    client.post(f"/control/sources/dead-letters/{record.public_id}/close/", {"status": "IGNORED"})
    record.refresh_from_db()
    assert record.status == "IGNORED"
    assert "RB3025" not in client.get("/control/sources/dead-letters/").content.decode()  # open only by default


def test_P3_T06_run_now_queues_an_import(client, brand, monkeypatch, django_capture_on_commit_callbacks):
    from apps.ingestion.adapters import base as adapter_base

    monkeypatch.setattr(adapter_base, "download", lambda source: (b"<rss><channel></channel></rss>", 200, {}))
    root = User.objects.create_superuser("root@example.com", password=PASSWORD)
    sign_in_staff(client, root)
    client.post("/control/sources/new/", _form(brand))
    source = MerchantSource.objects.get()
    url = f"/control/sources/{source.public_id}/"
    assert client.post(f"{url}run/").status_code == 302 and not source.runs.exists()  # not approved yet
    client.post(f"{url}policy/", {"catalog_display_allowed": "on"})
    client.post(f"{url}move/", {"to": "POLICY_REVIEW"})
    client.post(f"{url}policy/approve/", {})
    assert "Run import now" in client.get(url).content.decode()
    with django_capture_on_commit_callbacks(execute=True):
        client.post(f"{url}run/")
    assert source.runs.get().status == "SUCCEEDED"


def test_P3_T11_partner_manager_takes_down_a_source_but_cannot_archive_a_brand(client):
    from apps.ingestion.tests.factories import make_feed_source

    source = make_feed_source()
    _member(client, roles.PARTNER_MANAGER)
    brand_url = f"/control/catalog/brands/{source.brand.public_id}/"
    page = client.get(brand_url).content.decode()
    assert "Take down this brand" in page and "Archive all products" not in page
    assert client.post(f"{brand_url}archive/", {"reason": "x"}).status_code == 403
    assert client.post(brand_url, {"name": "Changed"}).status_code == 403  # sees the brand, cannot edit it

    source_url = f"/control/sources/{source.public_id}/"
    assert "Take down this source" in client.get(source_url).content.decode()
    client.post(f"{source_url}takedown/", {"reason": "Brand request", "evidence": "email"})
    source.refresh_from_db()
    assert source.status == "TAKEN_DOWN"


def test_P3_T11_product_admin_archives_all_products_of_a_brand(client):
    from apps.ingestion.tests.factories import make_feed_source

    source = make_feed_source()
    _member(client, roles.PRODUCT_ADMIN)
    brand_url = f"/control/catalog/brands/{source.brand.public_id}/"
    assert "Take down this brand" not in client.get(brand_url).content.decode()
    client.post(f"{brand_url}archive/", {"reason": "Wrong prices"})
    source.refresh_from_db()
    assert (source.status, source.paused_reason) == ("PAUSED", "brand archived: Wrong prices")


def test_P3_T12_source_health_shows_yield_refusals_and_last_run(client):
    from django.utils import timezone

    from apps.ingestion.tests.factories import make_feed_source

    source = make_feed_source()
    now = timezone.now()
    ImportRun.objects.create(source=source, kind="FULL", status="SUCCEEDED", started_at=now,
                             counts={"fetched": 10, "dead_lettered": 1}, http_stats={"2xx": 9, "429": 1})  # fmt: skip
    ImportRun.objects.create(source=source, kind="FULL", status="FAILED", started_at=now,
                             counts={"fetched": 0}, http_stats={"403": 1})  # fmt: skip
    _member(client, roles.PARTNER_MANAGER)
    page = client.get("/control/sources/health/").content.decode()
    assert "Ray-Ban feed" in page and "90%" in page  # yield: 9 of 10 items usable
    assert "18%" in page and "(2/11)" in page  # 2 of 11 requests refused
    assert 'class="table-warning"' in page  # a failed run puts the source on top, highlighted
    assert client.get("/control/sources/health/?days=999").status_code == 200  # unknown window → 7 days


def test_P3_T13_source_form_offers_the_registered_spiders(client, brand):
    _member(client, roles.PRODUCT_ADMIN)
    page = client.get("/control/sources/new/").content.decode()
    assert "Shopify store" in page and "Website with schema.org microdata / RDFa" in page
    website = {"type": "ALLOWED_SCRAPE", "adapter": "", "base_url": "https://shop.example.com/collections/all"}
    page = client.post("/control/sources/new/", _form(brand, **website, spider_name="nope")).content.decode()
    assert "Choose one of the listed website spiders." in page and not MerchantSource.objects.exists()
    client.post("/control/sources/new/", _form(brand, **website, spider_name="shopify"))
    assert MerchantSource.objects.get().spider_name == "shopify"


def test_P3_T16_source_page_lists_restore_points_and_restores(client, monkeypatch):
    from apps.ingestion import services as ingestion_services
    from apps.ingestion.adapters import base as adapter_base
    from apps.ingestion.tests.factories import make_feed_source
    from apps.ingestion.tests.test_runs import _feed, _item

    source = make_feed_source()
    monkeypatch.setattr(adapter_base, "download", lambda source: (_feed(_item("RB3025-001")), 200, {}))
    from apps.ingestion import media

    def no_images(url, delay_s=0):
        raise media.MediaError("busy", 503)  # no image requests leave the test

    monkeypatch.setattr(media, "download", no_images)
    run = ingestion_services.run_source(source=source)
    assert run is not None
    _member(client, roles.PRODUCT_ADMIN)
    url = f"/control/sources/{source.public_id}/"
    page = client.get(url).content.decode()
    assert "Last good imports (restore points)" in page and "1 products, 1 offers" in page
    client.post(f"{url}rollback/{run.public_id}/")
    source.refresh_from_db()
    assert source.status == "PAUSED" and ImportRun.objects.filter(kind="ROLLBACK").exists()


def test_P3_T18_alerts_screen_lists_and_acknowledges(client):
    from apps.ingestion.models import CatalogAlert
    from apps.ingestion.tests.factories import make_feed_source

    source = make_feed_source()
    alert = CatalogAlert.objects.create(source=source, kind="CATALOG_DROP",
                                        details={"before": 10, "now": 2, "percent": 80.0})  # fmt: skip
    _member(client, roles.PARTNER_MANAGER)  # may look, may not acknowledge
    page = client.get("/control/sources/alerts/").content.decode()
    assert "Catalog Drop" in page and "10 → 2 items (80.0% fewer)" in page and "Acknowledge" not in page
    assert client.post(f"/control/sources/alerts/{alert.pk}/acknowledge/").status_code == 403
    client.logout()
    _member(client, roles.PRODUCT_ADMIN)
    client.post(f"/control/sources/alerts/{alert.pk}/acknowledge/")
    alert.refresh_from_db()
    assert alert.acknowledged_at is not None
