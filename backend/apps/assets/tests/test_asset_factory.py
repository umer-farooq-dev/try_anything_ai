"""P6 acceptance (phase-06.md): generation rules, validators, review/publish/rollback, materials, tryon-config.
The FakeInferenceProvider plays our gpu_service; storage is moto."""

import io
from decimal import Decimal

import boto3
import pytest
from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.utils import timezone
from moto import mock_aws
from PIL import Image

from apps.assets import services
from apps.assets.enums import CHECKLIST, AssetStatus, JobError, VersionState
from apps.assets.models import AssetGenerationJob, KindProfile, ModelRegistryEntry, TryOnAsset
from apps.catalog import services as catalog_services
from apps.catalog.models import Product, ProductDimension, ProductMedia, Variant
from apps.catalog.tests.test_public_api import _brand, _category
from apps.core import storage
from apps.core.exceptions import DomainError
from apps.tryon.providers.fake import FakeInferenceProvider, fake_glb

pytestmark = pytest.mark.django_db
User = get_user_model()
FULL_CHECKLIST = dict.fromkeys(CHECKLIST, True)


@pytest.fixture(autouse=True)
def s3():
    FakeInferenceProvider.reset()
    with mock_aws():
        client = boto3.client("s3", region_name="us-east-1")
        for purpose in ("public-assets", "ingestion-raw"):
            client.create_bucket(Bucket=storage.bucket_name(purpose))
        yield client


@pytest.fixture
def registry():
    for purpose, name in (("BG_REMOVAL", "fake-rembg"), ("IMAGE_TO_3D", "fake-3d")):
        ModelRegistryEntry.objects.create(purpose=purpose, name=name, version="1", code_licence="MIT",
                                          weights_licence="MIT", commercial_allowed=True, is_active=True)  # fmt: skip


@pytest.fixture
def glasses(s3):
    brand = _brand("Ray-Ban")
    eyewear = _category("Eyewear", kind="GLASSES")
    sources = apps.get_model("ingestion", "MerchantSource").objects
    source = sources.create(brand=brand, name="RB", type="BRAND_API", base_url="https://x.test")
    apps.get_model("ingestion", "SourcePolicy").objects.create(source=source, approved_at=timezone.now(),
                                                               catalog_display_allowed=True,
                                                               media_transform_allowed=True)  # fmt: skip
    product = Product.objects.create(brand=brand, category=eyewear, title="Wayfarer", slug="rb-wayfarer",
                                     status="PUBLISHED", first_seen_at=timezone.now())  # fmt: skip
    variant = Variant.objects.create(product=product, source=source, source_variant_id="w1", color_family="BLACK")
    ProductDimension.objects.create(product=product, key="FRAME_WIDTH_MM", value_mm=Decimal("142"))
    ProductDimension.objects.create(product=product, key="TEMPLE_MM", value_mm=Decimal("145"))
    image = io.BytesIO()
    Image.new("RGB", (64, 64), "white").save(image, "JPEG")
    s3.put_object(Bucket=storage.bucket_name("public-assets"), Key="m/w.jpg", Body=image.getvalue())
    media = ProductMedia.objects.create(product=product, variant=variant, source_url="https://x.test/w.jpg",
                                        object_key="m/w.jpg", sha256="a" * 64, image_class="CLEAN_PRODUCT",
                                        rights_status="APPROVED")  # fmt: skip
    product.primary_media = media
    product.save()
    KindProfile.objects.filter(kind="GLASSES").update(tryon_mode="LIVE_3D")  # Phase 6/7 test the 3D pipeline
    return product


def _generate(product, **extra):
    with TestCase.captureOnCommitCallbacks(execute=True):
        job = services.request_generation(product=product, **extra)
    job.refresh_from_db()
    return job


def _approve_and_publish(version, reviewer):
    services.review(version=version, decision="APPROVE", checklist=FULL_CHECKLIST, notes="", reviewer=reviewer)
    return services.publish(version=version, actor=reviewer)


@pytest.fixture
def reviewer():
    return User.objects.create_user("rev@example.com", password="x" * 12, is_staff=True)


def test_P6_T04_pipeline_makes_a_scaled_validated_version(glasses, registry):
    job = _generate(glasses)
    assert job.status == "DONE" and FakeInferenceProvider.calls == ["bg", "3d"]
    version = job.result_version
    assert version.state == VersionState.AUTO_VALIDATED, version.validation_report
    assert abs(version.dimensions_mm["width"] - 142) < 1 and version.thumbnails.keys() == {"front", "side", "top"}
    assert version.calibration["anchor"] == "NOSE_BRIDGE" and job.gpu_seconds == Decimal("3.00")
    assert TryOnAsset.objects.get(product=glasses).status == AssetStatus.IN_REVIEW


def test_F3_preparation_orchestrator_uses_database_profile_and_reports_readiness(glasses, registry):
    from apps.assets import selectors

    with TestCase.captureOnCommitCallbacks(execute=True):
        outcome, job = services.prepare_product(product=glasses)
    assert outcome == "queued" and job is not None  # the job runs after the commit
    job.refresh_from_db()
    assert job.status == "DONE"
    readiness = selectors.preparation_readiness(glasses)
    assert readiness["ready"] is False  # the generated 3D version still requires Rizz review/publish
    assert "asset_in_review" in readiness["reasons"]


def test_P6_T04_no_clean_image_fails_without_a_gpu_call(glasses, registry):
    ProductMedia.objects.update(image_class="ON_MODEL")
    job = _generate(glasses)
    assert (job.status, job.error_code) == ("FAILED", JobError.NO_CLEAN_IMAGE) and FakeInferenceProvider.calls == []


def test_P6_T04_source_policy_without_transform_right_refuses(glasses, registry):
    apps.get_model("ingestion", "SourcePolicy").objects.update(media_transform_allowed=False)
    with pytest.raises(DomainError):
        services.request_generation(product=glasses)
    assert not AssetGenerationJob.objects.exists()


def test_P6_T04_unregistered_or_non_commercial_model_is_licence_blocked(glasses, registry):
    ModelRegistryEntry.objects.filter(purpose="IMAGE_TO_3D").update(commercial_allowed=False)
    job = _generate(glasses)
    assert job.error_code == JobError.LICENCE_BLOCKED and FakeInferenceProvider.calls == []


def test_P6_T04_gpu_reporting_another_model_is_licence_blocked(glasses, registry):
    ModelRegistryEntry.objects.filter(purpose="IMAGE_TO_3D").update(name="trellis-2")
    job = _generate(glasses)
    assert job.error_code == JobError.LICENCE_BLOCKED  # the GPU answered with fake-3d, not the registered one


def test_P6_T04_same_product_and_image_twice_is_one_job(glasses, registry):
    first, second = _generate(glasses), _generate(glasses)
    assert first.pk == second.pk and AssetGenerationJob.objects.count() == 1


def test_P6_T07_glb_five_percent_too_wide_fails_dimensions(glasses, registry, reviewer):
    wide = fake_glb()
    upload = SimpleUploadedFile("w.glb", wide, content_type="model/gltf-binary")
    ProductDimension.objects.filter(key="FRAME_WIDTH_MM").update(value_mm=Decimal("190"))  # fake is 200 mm wide
    version = services.upload_glb(product=glasses, upload=upload, origin="ARTIST", rescale=False, actor=reviewer)
    dimension = next(c for c in version.validation_report["checks"] if c["name"] == "dimensions")
    assert version.state == VersionState.REJECTED and not dimension["passed"]


def test_P6_T09_publish_needs_approval_and_rollback_restores_v1(client, glasses, registry, reviewer):
    v1 = _generate(glasses).result_version
    with pytest.raises(DomainError) as error:
        services.publish(version=v1, actor=reviewer)
    assert error.value.code == "INVALID_STATE_TRANSITION"
    _approve_and_publish(v1, reviewer)
    glasses.refresh_from_db()
    assert glasses.tryon_mode == "LIVE_3D"

    ProductMedia.objects.update(sha256="b" * 64)  # a new image → a new job and version
    v2 = _generate(glasses).result_version
    _approve_and_publish(v2, reviewer)
    v1.refresh_from_db()
    assert v1.state == VersionState.RETIRED

    services.rollback(asset=glasses.tryon_asset, to_version=v1, actor=reviewer)
    v2.refresh_from_db()
    assert v2.state == VersionState.RETIRED
    config = client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()
    assert config["asset_version"] == v1.public_id and config["glb_url"].endswith(".glb")


def test_P6_T10_material_overrides_reach_tryon_config(client, glasses, registry, reviewer):
    version = _generate(glasses).result_version
    variant = glasses.variants.get()
    services.save_material(version=version, variant=variant, overrides={"*": {"base_color": "#1a1a1a"}},
                           actor=reviewer)  # fmt: skip
    _approve_and_publish(version, reviewer)
    config = client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()
    assert config["materials"] == [{"variant": variant.public_id, "overrides": {"*": {"base_color": "#1A1A1A"}}}]


def test_P6_T09_approval_needs_the_full_checklist(glasses, registry, reviewer):
    version = _generate(glasses).result_version
    with pytest.raises(DomainError):
        services.review(version=version, decision="APPROVE", checklist={"scale_ok": True}, notes="",
                        reviewer=reviewer)  # fmt: skip


def test_P6_bulk_generation_queues_every_eligible_product_of_a_brand(glasses, registry, reviewer):
    other = Product.objects.create(brand=glasses.brand, category=glasses.category, title="Clubmaster",
                                   slug="rb-club", status="PUBLISHED", first_seen_at=timezone.now())  # fmt: skip
    Variant.objects.create(product=other, source=glasses.variants.get().source, source_variant_id="c1")
    with TestCase.captureOnCommitCallbacks(execute=True):
        counts = services.bulk_generate(brand=glasses.brand, actor=reviewer)
    assert counts == {"queued": 1, "NO_CLEAN_IMAGE": 1}


def test_P6_no_unapproved_asset_is_public(client, glasses, registry):
    _generate(glasses)
    config = client.get(f"/api/v1/products/{glasses.public_id}/tryon-config").json()
    assert (config["mode"], config["fallback"]) == ("NONE", "GALLERY") and "glb_urls" not in config
    assert config["preparation"]["ready"] is False  # F3: says why it is not ready yet


def test_P6_catalog_mode_falls_back_when_unpublished(glasses, registry, reviewer):
    version = _generate(glasses).result_version
    _approve_and_publish(version, reviewer)
    services.unpublish(asset=glasses.tryon_asset, actor=reviewer)
    glasses.refresh_from_db()
    assert glasses.tryon_mode == "NONE" and catalog_services  # module used for the product mode


def test_P6_console_pages_and_pdp_viewer(client, glasses, registry, reviewer):
    from conftest import sign_in_staff

    admin = User.objects.create_superuser("root@example.com", password="x" * 12)
    sign_in_staff(client, admin)
    job = _generate(glasses)
    version = job.result_version
    for path in ("/control/assets/", "/control/assets/review/", "/control/assets/jobs/", "/control/assets/bulk/",
                 "/control/assets/settings/", "/control/assets/models/", "/control/settings/gpu/",
                 f"/control/assets/versions/{version.public_id}/", f"/control/assets/{version.asset.public_id}/",
                 f"/control/catalog/products/{glasses.public_id}/"):  # fmt: skip
        assert client.get(path).status_code == 200, path
    review = client.post(f"/control/assets/versions/{version.public_id}/review/",
                         {"decision": "APPROVE", "opened_at": "0", **dict.fromkeys(CHECKLIST, "on")})  # fmt: skip
    assert review.status_code == 302
    client.post(f"/control/assets/versions/{version.public_id}/publish/")
    version.refresh_from_db()
    assert version.state == VersionState.PUBLISHED
    client.logout()
    pdp = client.get(f"/p/{glasses.slug}/").content.decode()
    assert "<model-viewer" in pdp and version.public_high_key in pdp


def test_P6_open_meshes_split_without_extra_graph_libraries():
    """Real GLBs (lenses, straps) have open surfaces: splitting them must not need hole repair (networkx)."""
    import numpy as np
    import trimesh

    from apps.assets import geometry

    corners = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0], [5, 5, 0], [5.01, 5, 0], [5, 5.01, 0]], dtype=float)
    sheet = trimesh.Trimesh(vertices=corners, faces=np.array([[0, 1, 2], [3, 4, 5]]))
    kept = geometry.remove_debris([sheet], min_share_pct=1.0)
    assert len(kept) == 1 and len(kept[0].faces) == 1 and geometry.debris_share([sheet]) < 1


def test_P6_glass_lenses_stay_see_through_after_processing():
    """trimesh drops KHR_materials_transmission; lenses must not come out solid black (P7 live try-on)."""
    import json
    import struct

    import trimesh

    from apps.assets import geometry

    lens = trimesh.creation.box(extents=[0.05, 0.04, 0.002])
    lens.visual = trimesh.visual.TextureVisuals(material=trimesh.visual.material.PBRMaterial(
        name="lens", baseColorFactor=[10, 10, 10, 255]))  # fmt: skip
    glb = trimesh.Scene([lens]).export(file_type="glb")
    length = struct.unpack("<I", glb[12:16])[0]
    doc = json.loads(glb[20 : 20 + length])
    doc["materials"][0]["extensions"] = {"KHR_materials_transmission": {"transmissionFactor": 1}}
    chunk = json.dumps(doc).encode().ljust((len(json.dumps(doc)) + 3) // 4 * 4, b" ")
    rest = glb[20 + length :]
    glass = struct.pack("<4sII", b"glTF", 2, 12 + 8 + len(chunk) + len(rest)) + struct.pack("<I4s", len(chunk), b"JSON")
    out = geometry.export(geometry.load(glass + chunk + rest))
    exported = json.loads(out[20 : 20 + struct.unpack("<I", out[12:16])[0]])
    material = exported["materials"][0]
    assert material["alphaMode"] == "BLEND" and material["pbrMetallicRoughness"]["baseColorFactor"][3] < 1
    assert "NORMAL" in exported["meshes"][0]["primitives"][0]["attributes"]  # else viewers shade flat (glare)
