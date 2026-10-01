import io

import boto3
import numpy as np
import pytest
from moto import mock_aws
from PIL import Image

from apps.catalog import services as catalog_services
from apps.catalog.models import Product, ProductMedia
from apps.core import storage
from apps.core.models import AuditEvent
from apps.ingestion import media, services
from apps.ingestion.tests.conftest import png
from apps.ingestion.tests.test_runs import _feed, _item

pytestmark = pytest.mark.django_db


def _image(size, boxes=()):
    return Image.open(io.BytesIO(png(size, boxes))).convert("RGB")


def _photo(size):
    """A busy scene: coloured patches right up to the edges."""
    patches = np.random.default_rng(0).integers(0, 256, (16, 16, 3), dtype=np.uint8)
    return Image.fromarray(patches).resize(size, Image.Resampling.NEAREST)


@pytest.mark.parametrize(
    ("image", "people", "expected"),
    [
        (lambda: _image((1000, 1000), [(300, 300, 700, 700)]), 0, "CLEAN_PRODUCT"),
        (lambda: _image((1200, 800), [(100, 200, 400, 600), (700, 200, 1000, 600)]), 0, "MULTI_ITEM"),
        (lambda: _photo((1000, 1000)), 1, "ON_MODEL"),
        (lambda: _photo((1000, 1000)), 2, "MULTI_ITEM"),
        (lambda: _photo((600, 600)), 0, "DETAIL"),
        (lambda: _photo((1000, 1000)), 0, "UNKNOWN"),
    ],
)
def test_P3_T09_classifier_rules(image, people, expected):
    assert media.classify(image(), people=people) == expected


def test_P3_T09_unsafe_files_and_addresses_are_refused():
    with pytest.raises(media.MediaError, match="not_an_image"):
        media.read_image(b"<svg onload=alert(1)>")
    bomb = io.BytesIO()
    Image.new("1", (8000, 8000)).save(bomb, "PNG")  # tiny file, 64 MP once decoded
    with pytest.raises(media.MediaError, match="too_large"):
        media.read_image(bomb.getvalue())
    for url in ("http://127.0.0.1/a.jpg", "https://10.0.0.5/a.jpg", "http://169.254.169.254/latest", "file:///etc/x"):
        with pytest.raises(media.MediaError, match="blocked_address"):
            media._public_host(url)


def test_P3_T09_import_downloads_sizes_and_classifies_new_images(source, feed, images):
    images["body"] = png((1200, 900), [(300, 200, 900, 700)])
    run = services.run_source(source=source)
    item = ProductMedia.objects.get()  # both variants show the same image
    assert (item.width, item.height, item.image_class, item.object_key) == (1200, 900, "CLEAN_PRODUCT", "")
    assert run is not None and run.counts["media_checked"] == 1
    assert Product.objects.get().quality_score == 95  # the ≥ 800 px image now earns the media points

    feed["body"] = _feed(_item("RB3025-001", price="149.00 EUR"))
    again = services.run_source(source=source)
    assert again is not None and again.counts["media_checked"] == 0  # known images are not fetched again


def test_P3_T09_staff_class_survives_and_media_health_removes_gone_images(source, feed, images):
    services.run_source(source=source)
    item = ProductMedia.objects.get()
    catalog_services.set_image_class(media=item, image_class="DETAIL", actor=None)
    assert AuditEvent.objects.filter(action="media.image_class_set", target_public_id=item.public_id).exists()

    run = services.run_source(source=source, kind="MEDIA_HEALTH")
    item.refresh_from_db()
    assert run is not None and run.counts["media_checked"] == 1 and item.image_class == "DETAIL"

    images["body"] = media.MediaError("gone", 404)
    run = services.run_source(source=source, kind="MEDIA_HEALTH")
    product = Product.objects.get()
    assert run is not None and run.counts["media_removed"] == 1 and run.http_stats["404"] == 1
    assert not ProductMedia.objects.exists() and product.primary_media is None
    assert "NO_MEDIA" in product.unpublished_reasons


def test_P3_T09_same_file_under_two_addresses_is_kept_once(source, feed, images):
    services.run_source(source=source)
    product = Product.objects.get()
    ProductMedia.objects.create(product=product, source_url="https://cdn.example/copy.jpg", sha256="x" * 64,
                                rights_status="APPROVED", sort_order=1)  # fmt: skip
    services.run_source(source=source, kind="MEDIA_HEALTH")  # both addresses serve the same bytes
    assert ProductMedia.objects.count() == 1 and product.primary_media_id == ProductMedia.objects.get().pk


def test_P3_T09_a_copy_is_stored_only_when_the_policy_allows(source, feed, images):
    source.policy.media_store_allowed = True
    source.policy.save()
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        client.create_bucket(Bucket=storage.bucket_name("public-assets"))
        services.run_source(source=source)
        item = ProductMedia.objects.get()
        stored = client.get_object(Bucket=storage.bucket_name("public-assets"), Key=item.object_key)
        assert stored["ContentType"] == "image/jpeg" and item.object_key.endswith(f"{item.public_id}.jpg")
        assert Image.open(io.BytesIO(stored["Body"].read())).getexif() == {}


def test_P3_T09_pose_model_finds_nobody_in_a_product_shot(monkeypatch):
    """The real MediaPipe model (downloaded once, hash-checked)."""
    monkeypatch.undo()  # drop the test double from conftest
    assert media.count_people(_image((640, 480), [(200, 150, 440, 330)])) == 0


def test_P3_T09_a_product_waits_for_its_images_instead_of_going_to_review(source, feed, images):
    from apps.catalog.models import SiteSetting

    SiteSetting.objects.update_or_create(pk=1, defaults={"publish_min_quality": 90})  # needs the image points
    images["body"] = png((1200, 900), [(300, 200, 900, 700)])
    services.run_source(source=source)
    product = Product.objects.get()
    assert (product.status, product.quality_score, product.unpublished_reasons) == ("PUBLISHED", 95, [])
