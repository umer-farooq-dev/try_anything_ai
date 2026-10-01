import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.cache import cache
from django_celery_beat.models import PeriodicTask

from apps.accounts import roles
from apps.accounts import services as accounts_services
from apps.catalog.models import Brand, Product, ProductMedia
from apps.core.exceptions import DomainError, RetryableError
from apps.core.models import AuditEvent
from apps.ingestion import services
from apps.ingestion.tests.test_runs import _feed, _item
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()


def _imported(source, feed):
    feed["body"] = _feed(_item("RB3025-001"), _item("RB4000", group="RB4000", title="Clubmaster"))
    services.run_source(source=source)
    assert Product.objects.filter(status="PUBLISHED").count() == 2


def test_P3_T11_taken_down_source_archives_all_products_within_the_task_run(
    source,
    feed,
    django_capture_on_commit_callbacks,
):
    _imported(source, feed)
    with django_capture_on_commit_callbacks(execute=True):  # the takedown task runs (eagerly) after commit
        services.take_down_source(source=source, reason="Brand request", evidence="email 2026-10-01", actor=None)
    source.refresh_from_db()
    assert source.status == "TAKEN_DOWN" and not services.can_run(source)
    assert set(Product.objects.values_list("status", flat=True)) == {"ARCHIVED"}
    assert all("TAKEN_DOWN" in reasons for reasons in Product.objects.values_list("unpublished_reasons", flat=True))
    assert set(ProductMedia.objects.values_list("rights_status", flat=True)) == {"REVOKED"}
    assert not PeriodicTask.objects.filter(name__contains=source.public_id, enabled=True).exists()
    evidence = AuditEvent.objects.get(action="source.takedown_requested")
    assert evidence.after == {"reason": "Brand request", "evidence": "email 2026-10-01"}
    assert AuditEvent.objects.get(action="source.takedown_done").after == {"archived": 2, "copies_deleted": 0}
    assert services.run_source(source=source) is None  # never imports again

    with pytest.raises(DomainError):  # final: no way back, no second takedown
        services.take_down_source(source=source, reason="again", evidence="x", actor=None)


def test_P3_T11_takedown_needs_reason_and_evidence_and_waits_for_a_running_import(source, feed):
    with pytest.raises(DomainError) as error:
        services.take_down_source(source=source, reason="Brand request", evidence=" ", actor=None)
    assert error.value.fields == {"evidence": ["evidence_required"]}
    cache.add(f"lock:source:{source.public_id}", "importing", 60)
    with pytest.raises(RetryableError):
        services.archive_taken_down(source)


def test_P3_T11_brand_takedown_hides_the_brand_and_takes_down_its_sources(
    source,
    feed,
    django_capture_on_commit_callbacks,
):
    _imported(source, feed)
    with django_capture_on_commit_callbacks(execute=True):
        assert services.take_down_brand(brand=source.brand, reason="Legal", evidence="letter", actor=None) == 1
    brand = Brand.objects.get()
    source.refresh_from_db()
    assert (brand.status, source.status) == ("TAKEN_DOWN", "TAKEN_DOWN")
    assert set(Product.objects.values_list("status", flat=True)) == {"ARCHIVED"}


def test_P3_T11_archive_all_products_of_a_brand_at_once(source, feed):
    _imported(source, feed)
    Product.objects.filter(title="Clubmaster").update(status="VALIDATED")  # goes through REVIEW to ARCHIVED
    assert services.archive_brand(brand=source.brand, reason="Wrong prices", actor=None) == 2
    source.refresh_from_db()
    assert set(Product.objects.values_list("status", flat=True)) == {"ARCHIVED"}
    assert (source.status, source.paused_reason) == ("PAUSED", "brand archived: Wrong prices")
    assert AuditEvent.objects.get(action="brand.products_archived").after == {"reason": "Wrong prices", "archived": 2}

    services.move_source(source=source, to="ACTIVE", actor=None)  # staff resume: archived products stay archived
    services.run_source(source=source)
    assert set(Product.objects.values_list("status", flat=True)) == {"ARCHIVED"}


def test_P3_T11_console_roles(client, source, feed):
    accounts_services.sync_roles()
    partner = User.objects.create_user("pm@example.com", password="x" * 12, is_staff=True)
    partner.groups.add(Group.objects.get(name=roles.PARTNER_MANAGER))
    sign_in_staff(client, User.objects.get(pk=partner.pk))
    brand_url = f"/control/catalog/brands/{source.brand.public_id}/"
    page = client.get(brand_url).content.decode()
    assert "Take down this brand" in page and "Archive all products" not in page  # Partner Manager
    assert client.post(f"{brand_url}archive/", {"reason": "x"}).status_code == 403
    assert client.post(brand_url, {"name": "Changed"}).status_code == 403  # sees the brand, cannot edit it

    source_url = f"/control/sources/{source.public_id}/"
    assert "Take down this source" in client.get(source_url).content.decode()
    client.post(f"{source_url}takedown/", {"reason": "Brand request", "evidence": "email"})
    source.refresh_from_db()
    assert source.status == "TAKEN_DOWN"
