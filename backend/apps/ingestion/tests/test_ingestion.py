from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.db import IntegrityError
from django.utils import timezone

from apps.catalog import services as catalog_services
from apps.core.exceptions import DomainError, ImmutableRecordError
from apps.core.models import AuditEvent
from apps.ingestion import services
from apps.ingestion.models import DeadLetterRecord, ImportRun, SourceProductRecord

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def brand():
    return catalog_services.save_brand(
        name="Ray-Ban", slug="", country="", tier="PREMIUM", status="ACTIVE",
        is_featured=False, featured_rank=None, description="",
    )  # fmt: skip


def _source(brand, **extra):
    fields = {
        "brand": brand, "name": "Ray-Ban feed", "type": "AFFILIATE_FEED", "base_url": "https://feed.example.com/rb.xml",
        "allowed_domains": [], "spider_name": "", "adapter": "google_feed", "js_rendered_patterns": [],
        "schedule": {"price_minutes": 30, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7},
        "max_concurrency": 1, "download_delay_s": Decimal("2.0"), "stale_after_hours": 48,
        "price_change_alert_percent": Decimal(50), "catalog_drop_alert_percent": Decimal(30),
        "content_language": "en", "ship_scope": "LISTED", "ship_countries": ["us", "DE"],
    }  # fmt: skip
    return services.save_source(**(fields | extra))


def _approvable(source):
    facts = {name: "" for name in services.POLICY_FACTS} | {"catalog_display_allowed": True, "robots_allows": True}
    services.save_policy(source=source, facts=facts, actor=None)


def test_P3_T02_new_source_is_proposed_with_an_empty_policy(brand):
    source = _source(brand)
    assert (source.status, source.allowed_domains, source.ship_countries) == (
        "PROPOSED", ["feed.example.com"], ["DE", "US"],
    )  # fmt: skip
    assert source.policy.approved_at is None and not services.can_run(source)
    assert AuditEvent.objects.filter(action="source.created", target_public_id=source.public_id).exists()


def test_P3_T02_schedule_price_minutes_5_is_a_validation_error(brand):
    with pytest.raises(DomainError) as error:
        _source(brand, schedule={"price_minutes": 5, "new_arrivals_hours": 6, "full_hours": 24, "media_days": 7})
    assert error.value.fields == {"price_minutes": ["below_minimum"]}


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("max_concurrency", 3),
        ("download_delay_s", Decimal("1.5")),
        ("base_url", "http://feed.example.com/rb.xml"),
        ("ship_countries", ["ZZ"]),
        ("content_language", "xx"),
    ],
)
def test_P3_T02_politeness_and_inputs_are_enforced(brand, field, value):
    with pytest.raises(DomainError):
        _source(brand, **{field: value})


def test_P3_T02_policy_approval_activates_and_changes_withdraw_it(brand):
    source = _source(brand)
    services.move_source(source=source, to="POLICY_REVIEW", actor=None)
    with pytest.raises(DomainError):
        services.approve_policy(source=source, expires_at=None, actor=None)  # catalog display not allowed yet
    _approvable(source)
    admin = User.objects.create_superuser("root@example.com", password="x" * 12)
    services.approve_policy(source=source, expires_at=timezone.now() + timedelta(days=365), actor=admin)
    source.refresh_from_db()
    assert source.status == "ACTIVE" and services.can_run(source)

    facts = {name: "" for name in services.POLICY_FACTS} | {"catalog_display_allowed": True, "notes": "new terms"}
    services.save_policy(source=source, facts=facts, actor=None)
    source.refresh_from_db()
    assert source.policy.approved_at is None and not services.can_run(source)  # must be approved again


def test_P3_T02_scraping_needs_robots_and_expired_policies_stop_the_source(brand):
    source = _source(brand, type="ALLOWED_SCRAPE", spider_name="jsonld")
    services.save_policy(
        source=source, facts={name: "" for name in services.POLICY_FACTS} | {"catalog_display_allowed": True},
        actor=None,
    )  # fmt: skip
    with pytest.raises(DomainError) as error:
        services.approve_policy(source=source, expires_at=None, actor=None)
    assert error.value.fields == {"robots_allows": ["required_for_scraping"]}
    _approvable(source)
    services.move_source(source=source, to="POLICY_REVIEW", actor=None)
    services.approve_policy(source=source, expires_at=None, actor=None)
    source.refresh_from_db()
    source.policy.expires_at = timezone.now() - timedelta(minutes=1)
    assert not services.can_run(source)


def test_P3_T02_staff_moves_follow_docs06(brand):
    source = _source(brand)
    with pytest.raises(DomainError):
        services.move_source(source=source, to="ACTIVE", actor=None)  # only through policy approval
    services.move_source(source=source, to="POLICY_REVIEW", actor=None)
    _approvable(source)
    services.approve_policy(source=source, expires_at=None, actor=None)
    source.refresh_from_db()
    services.move_source(source=source, to="PAUSED", reason="merchant asked", actor=None)
    assert source.paused_reason == "merchant asked"
    services.move_source(source=source, to="ACTIVE", actor=None)
    services.move_source(source=source, to="DISABLED", actor=None)
    with pytest.raises(DomainError):
        services.move_source(source=source, to="ACTIVE", actor=None)


def test_P3_T02_records_are_immutable_and_identical_refetches_collide(brand):
    source = _source(brand)
    run = ImportRun.objects.create(source=source, kind="FULL")
    fields = {"source": source, "run": run, "source_product_id": "RB3025", "source_variant_id": "RB3025-001"}
    fields |= {"url": "https://x.example.com/rb3025", "payload": {"title": "Aviator"}, "payload_hash": "a" * 64}
    record = SourceProductRecord.objects.create(**fields)
    with pytest.raises(ImmutableRecordError):
        record.save()
    with pytest.raises(IntegrityError):
        SourceProductRecord.objects.create(**fields)


def test_P3_T02_dead_letters_close_once(brand):
    source = _source(brand)
    run = ImportRun.objects.create(source=source, kind="FULL")
    record = DeadLetterRecord.objects.create(source=source, run=run, reason_code="MISSING_PRICE")
    services.close_dead_letter(record=record, status="RESOLVED", actor=None)
    assert record.status == "RESOLVED" and record.resolved_at is not None
    with pytest.raises(DomainError):
        services.close_dead_letter(record=record, status="IGNORED", actor=None)
