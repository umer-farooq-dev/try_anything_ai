"""P11 acceptance (phase-11.md): aggregate-only reports with small counts suppressed, the scraping → API migration
keeping every public id, the end-of-agreement media flow, demo links and the console pages."""

import uuid
from datetime import timedelta
from decimal import Decimal

import boto3
import pytest
from django.contrib.auth import get_user_model
from django.core import signing
from django.utils import timezone
from moto import mock_aws

from apps.analytics.models import DailyFunnel, Event
from apps.catalog.models import Offer, Product, ProductMedia, Variant
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.core import storage
from apps.engagement.models import Favorite, SavedLook, SavedLookItem
from apps.ingestion import services as ingestion
from apps.ingestion.adapters import base as adapter_base
from apps.ingestion.models import MerchantSource
from apps.ingestion.tests.conftest import images  # noqa: F401 - fixture (no image leaves a test)
from apps.ingestion.tests.factories import approve_source, make_feed_source
from apps.partners import selectors, services
from apps.partners.models import BrandReport, PartnerAgreement
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


@pytest.fixture
def s3():
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        for purpose in ("public-assets", "exports"):
            client.create_bucket(Bucket=storage.bucket_name(purpose))
        yield client


@pytest.fixture
def staff():
    return User.objects.create_superuser("root@example.com", password=PASSWORD)


def test_P11_T02_report_is_aggregate_only_and_suppresses_small_counts(catalog, staff, s3):  # noqa: F811
    brand = catalog["rayban"]
    partner = services.create_partner(brand=brand, contact={"name": "Ana", "email": "ana@brand.example"},
                                      owner=staff, actor=staff)  # fmt: skip
    today = timezone.now().date()
    DailyFunnel.objects.create(day=today, brand=brand, product=catalog["aviator"], views=120, tryon_starts=31,
                               tryon_renders=25, saves=4, outbound_clicks=22)  # fmt: skip
    DailyFunnel.objects.create(day=today, brand=brand, product=catalog["wayfarer"], views=7, saves=2)
    for index in range(25):
        Event.objects.create(event_id=uuid.uuid4(), name="BRAND_VIEW", brand=brand, device_class="MOBILE",
                             subject_hash=f"h{index}", occurred_at=timezone.now())  # fmt: skip
    Event.objects.create(event_id=uuid.uuid4(), name="PDP_VIEW", brand=brand, device_class="DESKTOP",
                         occurred_at=timezone.now())  # fmt: skip

    report = services.generate_report(partner=partner, start=today - timedelta(days=6), end=today, actor=staff)
    m = report.metrics
    assert (m["views"], m["pdp_views"], m["tryon_starts"], m["outbound_clicks"]) == (152, 127, 31, 22)
    assert (m["saves"], m["vton_results"], m["conversions"]) == ("<20", "<20", None)
    assert [p["title"] for p in m["top_products"]] == ["Aviator Classic"]  # 7 views: not listed at all
    assert m["top_products"][0]["saves"] == "<20" and m["device_mix"] == {"DESKTOP": "<20", "MOBILE": 25}
    assert m["top_colors"] == [{"color": "BLACK", "views": 120}]
    text = str(m)
    assert "ana@brand.example" not in text and "@" not in text and "usr_" not in text and "h1" not in text

    body = s3.get_object(Bucket=storage.bucket_name("exports"), Key=report.object_key)["Body"].read().decode()
    assert "Ray-Ban" in body and "Aviator Classic" in body and "ana@brand.example" not in body
    assert "X-Amz-Signature" in services.report_link(report)  # signed, never public


def test_P11_T04_demo_link_is_signed_expiring_and_ends_with_the_partner(client, catalog, staff):  # noqa: F811
    partner = services.create_partner(brand=catalog["rayban"], contact={}, owner=None, actor=staff)
    token = services.demo_token(partner)
    page = client.get(f"/demo/{token}/")
    assert page.status_code == 200 and "Aviator Classic" in page.content.decode()
    assert "noindex" in page.content.decode()
    assert client.get(f"/demo/{token}x/").status_code == 410  # tampered
    stale = signing.TimestampSigner(salt=services.DEMO_SALT)
    real = signing.loads
    signing.loads = lambda *a, **k: real(*a, **{**k, "max_age": timedelta(seconds=-1)})
    try:
        assert client.get(f"/demo/{token}/").status_code == 410  # expired
    finally:
        signing.loads = real
    assert stale  # the same salt is used for every demo link
    for to in ("NEGOTIATING", "ACTIVE", "ENDED"):
        services.move_partner(partner=partner, to=to, actor=staff)
    assert client.get(f"/demo/{token}/").status_code == 410  # ended partner


def _item(new_id: str, link_id: str, title: str = "Aviator Classic", color: str = "Gold") -> str:
    group = link_id.split("-")[0]
    return f"""<item><g:id>{new_id}</g:id><g:item_group_id>{group}</g:item_group_id><title>{title}</title>
      <link>https://www.ray-ban.example/{link_id}</link><description>Metal frame</description>
      <g:image_link>https://cdn.example/RB3025.jpg</g:image_link><g:price>153.00 EUR</g:price>
      <g:availability>in stock</g:availability><g:color>{color}</g:color>
      <g:product_type>Women &gt; Sunglasses</g:product_type></item>"""


def _feed(*items: str) -> bytes:
    return f'<rss xmlns:g="http://base.google.com/ns/1.0"><channel>{"".join(items)}</channel></rss>'.encode()


def test_P11_T05_migration_keeps_ids_favorites_and_creates_no_duplicates(monkeypatch, images, staff):  # noqa: F811
    served = {"body": _feed(_item("RB3025-001", "RB3025-001"), _item("RB3025-002", "RB3025-002", color="Black"),
                            _item("RB4000", "RB4000", title="Clubmaster"))}  # fmt: skip
    monkeypatch.setattr(adapter_base, "download", lambda source: (served["body"], 200, {}))
    old = make_feed_source()
    ingestion.run_source(source=old)
    before = {v.public_id: v.product.public_id for v in Variant.objects.select_related("product")}
    products = set(Product.objects.values_list("public_id", flat=True))
    favorite = Favorite.objects.create(subject_type="USER", subject_id=staff.pk, product=Product.objects.earliest("id"))
    look = SavedLook.objects.create(subject_type="USER", subject_id=staff.pk, title="Mine")
    SavedLookItem.objects.create(look=look, product=favorite.product)

    target = ingestion.save_source(
        brand=old.brand, name="Ray-Ban API", type="PARTNER_API", base_url="https://api.ray-ban.example/feed",
        allowed_domains=["ray-ban.example"], spider_name="", adapter="google_feed", js_rendered_patterns=[],
        schedule=old.schedule, max_concurrency=1, download_delay_s=Decimal(2), stale_after_hours=48,
        price_change_alert_percent=Decimal(50), catalog_drop_alert_percent=Decimal(30), content_language="en",
        ship_scope="WORLDWIDE", ship_countries=[],
    )  # fmt: skip
    approve_source(target)
    ingestion.move_source(source=target, to="PAUSED", actor=None)
    # The official API uses its own ids; links match. One item is new, and Clubmaster has no match (manual review).
    served["body"] = _feed(_item("API-1", "RB3025-001"), _item("API-2", "RB3025-002", color="Black"),
                           _item("API-9", "RB9000", title="Erika"))  # fmt: skip
    migration = services.migrate_source(source=old, target=target, actor=staff)

    assert (migration.matched, migration.new_items) == (2, 1)
    assert [row["title"] for row in migration.unmatched] == ["Clubmaster"]
    after = {v.public_id: v.product.public_id for v in Variant.objects.select_related("product")}
    assert after == before  # every product and variant public id unchanged
    assert set(Variant.objects.filter(source=target).values_list("source_variant_id", flat=True)) == {"API-1", "API-2"}
    assert Offer.objects.filter(source=target).count() == 2
    old.refresh_from_db()
    assert (old.status, old.migrated_to) == ("DISABLED", target)
    favorite.refresh_from_db()
    assert Favorite.objects.count() == 1 and SavedLookItem.objects.get().product == favorite.product

    ingestion.move_source(source=target, to="ACTIVE", actor=None)
    ingestion.run_source(source=target)
    assert set(Product.objects.values_list("public_id", flat=True)) - products == {
        Product.objects.get(title="Erika").public_id}  # fmt: skip # only the genuinely new item
    with pytest.raises(Exception) as error:  # a source that already imported cannot be a target
        services.migrate_source(source=MerchantSource.objects.get(pk=old.pk), target=target, actor=staff)
    assert "INVALID_STATE_TRANSITION" in repr(error.value) or "target_has_products" in repr(error.value)


def test_P11_agreement_end_revokes_media_rights_once(images, staff, monkeypatch):  # noqa: F811
    monkeypatch.setattr(adapter_base, "download", lambda source: (_feed(_item("API-1", "RB1")), 200, {}))
    source = make_feed_source()
    MerchantSource.objects.filter(pk=source.pk).update(type="PARTNER_API")
    ingestion.run_source(source=source)
    assert ProductMedia.objects.exclude(rights_status="REVOKED").exists()
    partner = services.create_partner(brand=source.brand, contact={}, owner=None, actor=staff)
    for to in ("NEGOTIATING", "ACTIVE"):
        services.move_partner(partner=partner, to=to, actor=staff)
    agreement = services.save_agreement(partner=partner, agreement=None, rights={"media_display": True},
                                        commission_terms="5%", starts_at=timezone.now() - timedelta(days=30),
                                        ends_at=timezone.now() + timedelta(days=10), actor=staff)  # fmt: skip
    assert list(selectors.expiring_agreements(30)) == [agreement]  # the expiry alert
    assert services.end_expired_agreements() == 0
    PartnerAgreement.objects.filter(pk=agreement.pk).update(ends_at=timezone.now() - timedelta(minutes=1))

    with mock_aws():
        boto3.client("s3", region_name="us-east-1").create_bucket(Bucket=storage.bucket_name("public-assets"))
        assert services.end_expired_agreements() == 1
    assert not ProductMedia.objects.exclude(rights_status="REVOKED").exists()
    source.policy.refresh_from_db()
    assert (source.policy.media_display_allowed, source.policy.media_store_allowed) == (False, False)
    assert services.end_expired_agreements() == 0  # once


def test_P11_console_partner_pages(client, catalog, staff, s3):  # noqa: F811
    sign_in_staff(client, staff)
    response = client.post("/control/partners/", {"brand": catalog["rayban"].public_id, "contact_name": "Ana",
                                                   "contact_email": "ana@brand.example"})  # fmt: skip
    partner = selectors.partners().get()
    assert response["Location"] == f"/control/partners/{partner.public_id}/"
    page = client.get(response["Location"] + "?demo=1").content.decode()
    assert "/demo/" in page and "Ray-Ban" in page
    today = timezone.now().date()
    client.post(f"/control/partners/{partner.public_id}/reports/",
                {"period_start": str(today - timedelta(days=7)), "period_end": str(today)})  # fmt: skip
    report = BrandReport.objects.get()
    link = client.get(f"/control/partners/{partner.public_id}/reports/{report.public_id}/")
    assert link.status_code == 302 and "X-Amz-Signature" in link["Location"]
    terms = {"starts_at": str(today), "ends_at": str(today + timedelta(days=5)), "right_catalog": "on"}
    client.post(f"/control/partners/{partner.public_id}/agreements/", terms)
    assert partner.agreements.get().rights["catalog"] is True
    assert "Ray-Ban" in client.get("/control/partners/").content.decode()  # expiring-agreement alert
    for url in ("/control/partners/takedowns/", "/control/settings/partners/"):
        assert client.get(url).status_code == 200, url
