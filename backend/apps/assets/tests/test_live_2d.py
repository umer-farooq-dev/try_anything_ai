"""P9 acceptance (phase-09.md): 2D try-on from the product photo (no GPU), per-kind live switch, low-tier LOD."""

import io

import pytest
from PIL import Image, ImageDraw

from apps.assets import services
from apps.assets.models import AssetVersion, KindProfile
from apps.assets.tests.test_asset_factory import _approve_and_publish, _generate
from apps.catalog.models import ProductMedia
from apps.core import storage

pytestmark = pytest.mark.django_db


@pytest.fixture(autouse=True)
def glasses_in_2d(glasses):
    """Wearables default to 2D try-on (founder 2026-10-03); the shared fixture puts glasses on 3D for Phase 6/7."""
    KindProfile.objects.filter(kind="GLASSES").update(tryon_mode="LIVE_2D")


def _studio_photo(s3, width=900, height=420):
    """Dark glasses (two lenses and a bridge) on a white studio background, like a product page photo."""
    image = Image.new("RGB", (width, height), "white")
    draw = ImageDraw.Draw(image)
    draw.ellipse([40, 60, width // 2 - 30, height - 60], fill=(20, 20, 20))
    draw.ellipse([width // 2 + 30, 60, width - 40, height - 60], fill=(20, 20, 20))
    draw.rectangle([width // 2 - 40, 110, width // 2 + 40, 130], fill=(20, 20, 20))
    data = io.BytesIO()
    image.save(data, "JPEG")
    s3.put_object(Bucket=storage.bucket_name("public-assets"), Key="m/w.jpg", Body=data.getvalue())


def test_P9_2d_tryon_is_made_from_the_photo_and_goes_live_without_a_gpu_model(client, glasses, registry, s3):
    _studio_photo(s3)
    job = _generate(glasses)
    version = job.result_version
    assert job.status == "DONE", version.validation_report
    assert version.format == "SPRITE" and version.state == "PUBLISHED"
    assert version.dimensions_mm["width"] == 142.0 and 0 < version.dimensions_mm["height"] < 142
    glasses.refresh_from_db()
    assert glasses.tryon_mode == "LIVE_2D"
    config = client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()
    assert config["mode"] == "LIVE_2D" and config["sprite_url"].endswith(".png") and config["tracker"] == "face"
    assert config["size_mm"]["width"] == 142.0 and "glb_url" not in config


def test_P9_2d_needs_no_3d_licence_and_a_blank_photo_is_rejected(glasses, s3):
    from apps.assets.models import ModelRegistryEntry

    ModelRegistryEntry.objects.create(purpose="BG_REMOVAL", name="fake-rembg", version="1", code_licence="MIT",
                                      weights_licence="MIT", commercial_allowed=True, is_active=True)  # fmt: skip
    job = _generate(glasses)  # the fixture photo is plain white: nothing is left after background removal
    assert job.error_code == "VALIDATION_FAILED" and job.result_version.state == "REJECTED"


def test_P9_auto_publish_can_be_switched_off(glasses, registry, s3):
    _studio_photo(s3)
    services.settings_row().__class__.objects.update(auto_publish_sprites=False)
    assert _generate(glasses).result_version.state == "AUTO_VALIDATED"


def test_P9_T06_kind_switch_off_hides_2d_and_falls_back_for_3d_others_unaffected(
    client, glasses, registry, reviewer, s3
):
    _studio_photo(s3)
    _generate(glasses)
    KindProfile.objects.filter(kind="GLASSES").update(live_enabled=False)
    disabled = client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()
    assert disabled["mode"] == "NONE" and disabled["fallback"] == "GALLERY"
    assert "preparation" in disabled
    # A 3D model of the same kind falls back to the 360° viewer while live try-on for the kind is off.
    KindProfile.objects.filter(kind="GLASSES").update(tryon_mode="LIVE_3D")
    ProductMedia.objects.update(sha256="c" * 64)
    _approve_and_publish(_generate(glasses).result_version, reviewer)
    config = client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()
    assert config["mode"] == "VIEWER_360" and "tracker" not in config
    KindProfile.objects.filter(kind="GLASSES").update(live_enabled=True)
    assert client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()["mode"] == "LIVE_3D"


def test_P9_low_tier_devices_get_the_light_model(client, glasses, registry, reviewer):
    KindProfile.objects.filter(kind="GLASSES").update(tryon_mode="LIVE_3D")
    _approve_and_publish(_generate(glasses).result_version, reviewer)
    url = f"/api/v1/products/{glasses.public_id}/tryon-config?device=DESKTOP"
    assert client.get(url).json()["lod"] == "high"
    assert client.get(url + "&tier=LOW").json()["lod"] == "low"


def test_P9_T05_kind_default_calibration_starts_new_versions(glasses, registry, s3):
    _studio_photo(s3)
    KindProfile.objects.filter(kind="GLASSES").update(default_offset_mm=[0, -4, 2], default_rotation_deg=[5, 0, 0])
    version = AssetVersion.objects.get(pk=_generate(glasses).result_version.pk)
    assert version.calibration["offset_m"] == [0.0, -0.004, 0.002] and version.calibration["rotation_deg"] == [5, 0, 0]
