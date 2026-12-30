"""P8 acceptance (phase-08.md): upload checks, idempotent jobs, retries and release, the colour-switch cache, expiry,
ownership and the feature switch. The GPU is the test-only fake provider; ClamAV and person counting are replaced
with stand-ins here because neither a daemon nor the pose model is part of the unit-test run."""

import io
import uuid
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.utils import timezone
from PIL import Image
from waffle.models import Switch

from apps.accounts.models import ConsentPolicy
from apps.assets.models import ModelRegistryEntry
from apps.catalog.models import Category, ProductMedia
from apps.catalog.tests.test_public_api import API, catalog  # noqa: F401 - fixture
from apps.core import malware, people, storage
from apps.ingestion.models import SourcePolicy
from apps.subscriptions import selectors as plan_selectors
from apps.subscriptions.models import PlanEntitlement, UsageLedger
from apps.tryon import vton
from apps.tryon.models import TryOnJob, TryOnResult, VtonUpload
from apps.tryon.providers.fake import FakeInferenceProvider
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
JSON = "application/json"


def jpeg(size=(700, 1000)) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (180, 140, 120)).save(out, "JPEG")
    return out.getvalue()


@pytest.fixture
def setup(s3, catalog, monkeypatch, client):  # noqa: F811
    for purpose in ("private-uploads", "private-results"):
        s3.create_bucket(Bucket=storage.bucket_name(purpose))
    Switch.objects.update_or_create(name=vton.SWITCH, defaults={"active": True})
    ConsentPolicy.objects.create(purpose="PHOTO_UPLOAD", version="2026-10")
    ModelRegistryEntry.objects.create(purpose="VTON", name="fake-vton", version="1", code_licence="Apache-2.0",
                                      weights_licence="Apache-2.0", commercial_allowed=True,
                                      is_active=True)  # fmt: skip
    PlanEntitlement.objects.filter(feature__key="TRYON_PHOTO").update(value={"limit": 10})
    plan_selectors.invalidate_all()
    Category.objects.filter(pk=catalog["sunglasses"].pk).update(garment_type="FULL_BODY")  # a dress category here
    source = catalog["aviator"].variants.first().source
    SourcePolicy.objects.create(source=source, catalog_display_allowed=True, media_display_allowed=True,
                                media_transform_allowed=True, approved_at=timezone.now())  # fmt: skip
    for product in (catalog["aviator"], catalog["wayfarer"]):
        key = f"local/public-assets/{product.public_id}.jpg"
        s3.put_object(Bucket=storage.bucket_name("public-assets"), Key=key, Body=jpeg((600, 800)))
        ProductMedia.objects.filter(product=product).update(image_class="CLEAN_PRODUCT", object_key=key)
    # Tasks are queued on commit; a test transaction never commits, so run them at once (Celery is eager here).
    monkeypatch.setattr(vton.transaction, "on_commit", lambda func, *args, **kwargs: func())
    found = {"people": 1, "infected": False}
    monkeypatch.setattr(people, "count_people", lambda image: found["people"])
    monkeypatch.setattr(malware, "infected", lambda data: found["infected"])
    user = User.objects.create_user("ada@example.com", password="x" * 12)
    client.force_login(user)
    client.post(f"{API}/me/consents", {"purpose": "PHOTO_UPLOAD", "granted": True, "policy_version": "2026-10"},
                content_type=JSON)  # fmt: skip
    return {"s3": s3, "found": found, "user": user}


def _upload(client, s3, body: bytes, content_type="image/jpeg"):
    created = client.post(f"{API}/tryon/uploads", {"content_type": content_type, "bytes": len(body)},
                          content_type=JSON)  # fmt: skip
    assert created.status_code == 201, created.content
    upload = VtonUpload.objects.get(public_id=created.json()["id"])
    assert "X-Amz-Signature" in created.json()["upload_url"]  # signed PUT, private bucket
    s3.put_object(Bucket=storage.bucket_name("private-uploads"), Key=upload.object_key, Body=body)
    return client.post(f"{API}/tryon/uploads/{upload.public_id}/complete").json()


def _job(client, upload_id, product, key=None):
    variant = product.variants.first().public_id
    return client.post(f"{API}/tryon/jobs", {"upload": upload_id, "product": product.public_id, "variant": variant},
                       content_type=JSON, HTTP_IDEMPOTENCY_KEY=key or str(uuid.uuid4()))  # fmt: skip


def test_P8_T02_upload_checks_reject_disguised_files_and_crowds(client, setup):
    exe = b"\x89PNG\r\n\x1a\n" + b"MZ\x90\x00" + b"\x00" * 4000  # PNG header, executable inside
    assert _upload(client, setup["s3"], exe, "image/png") | {"expires_at": None} == {
        "id": VtonUpload.objects.get().public_id, "status": "REJECTED", "reject_reason": "BAD_TYPE",
        "expires_at": None}  # fmt: skip
    assert _upload(client, setup["s3"], jpeg(), "image/png")["reject_reason"] == "BAD_TYPE"  # type mismatch
    assert _upload(client, setup["s3"], jpeg((300, 300)))["reject_reason"] == "TOO_SMALL"
    setup["found"]["people"] = 2
    assert _upload(client, setup["s3"], jpeg())["reject_reason"] == "MULTIPLE_PEOPLE"
    setup["found"]["people"] = 0
    assert _upload(client, setup["s3"], jpeg())["reject_reason"] == "NO_PERSON"
    setup["found"].update(people=1, infected=True)
    assert _upload(client, setup["s3"], jpeg())["reject_reason"] == "MALWARE"
    for upload in VtonUpload.objects.filter(status="REJECTED"):  # a rejected photo is not kept
        assert "Contents" not in setup["s3"].list_objects_v2(Bucket=storage.bucket_name("private-uploads"),
                                                             Prefix=upload.object_key)  # fmt: skip

    setup["found"]["infected"] = False
    exif = io.BytesIO()
    image = Image.new("RGB", (700, 1000), "white")
    data = image.getexif()
    data[0x8825] = {2: (1.0, 2.0, 3.0)}  # GPS
    image.save(exif, "JPEG", exif=data)
    ok = _upload(client, setup["s3"], exif.getvalue())
    assert ok["status"] == "VALIDATED"
    stored = VtonUpload.objects.get(public_id=ok["id"])
    body = setup["s3"].get_object(Bucket=storage.bucket_name("private-uploads"), Key=stored.object_key)["Body"].read()
    assert b"Exif" not in body and stored.content_type == "image/jpeg" and (stored.width, stored.height) == (700, 1000)


def test_P8_jobs_are_idempotent_charged_once_and_colour_switch_is_cached(client, setup, catalog):  # noqa: F811
    upload = _upload(client, setup["s3"], jpeg())["id"]
    key = str(uuid.uuid4())
    first, again = _job(client, upload, catalog["aviator"], key), _job(client, upload, catalog["aviator"], key)
    assert first.status_code == 202 and first.json()["id"] == again.json()["id"] and TryOnJob.objects.count() == 1
    done = client.get(f"{API}/tryon/jobs/{first.json()['id']}").json()
    assert done["status"] == "SUCCEEDED" and "X-Amz-Signature" in done["result"]["url"]
    commits = UsageLedger.objects.filter(entry_type="COMMIT").count()
    assert commits == 1

    cached = _job(client, upload, catalog["aviator"])  # same photo, same colour, new request
    assert cached.json()["id"] == first.json()["id"] and UsageLedger.objects.count() == 2  # no new ledger entry

    other = catalog["aviator"].variants.first()
    switched = client.post(f"{API}/tryon/jobs/{first.json()['id']}/variant", {"variant": other.public_id},
                           content_type=JSON, HTTP_IDEMPOTENCY_KEY=str(uuid.uuid4()))  # fmt: skip
    assert switched.json()["id"] == first.json()["id"]  # the variant already made: from the cache
    job = TryOnJob.objects.get()
    assert (job.provider, job.model_version, job.gpu_seconds) == ("fake", "fake-vton@1", Decimal("1.50"))
    assert job.cost_estimate_amount == Decimal("1.50") * Decimal("0.000200")


def test_P8_provider_timeouts_retry_then_fail_and_release(client, setup, catalog):  # noqa: F811
    upload = _upload(client, setup["s3"], jpeg())["id"]
    FakeInferenceProvider.fail_with = "TIMEOUT"
    try:
        job = _job(client, upload, catalog["aviator"]).json()
    finally:
        FakeInferenceProvider.reset()
    row = TryOnJob.objects.get(public_id=job["id"])
    assert (row.status, row.error_code, row.attempts) == ("FAILED", "TIMEOUT", 3)
    assert list(UsageLedger.objects.values_list("entry_type", flat=True).order_by("id")) == ["RESERVE", "RELEASE"]
    assert not TryOnResult.objects.exists()


def test_P8_no_cleared_model_means_no_run(client, setup, catalog):  # noqa: F811
    ModelRegistryEntry.objects.filter(purpose="VTON").update(commercial_allowed=False)
    upload = _upload(client, setup["s3"], jpeg())["id"]
    job = TryOnJob.objects.get(public_id=_job(client, upload, catalog["aviator"]).json()["id"])
    assert (job.status, job.error_code) == ("FAILED", "POLICY")
    assert UsageLedger.objects.filter(entry_type="RELEASE").count() == 1


def test_P8_expired_photo_is_deleted_and_cannot_start_jobs(client, setup, catalog):  # noqa: F811
    upload_id = _upload(client, setup["s3"], jpeg())["id"]
    job = _job(client, upload_id, catalog["aviator"]).json()
    VtonUpload.objects.filter(public_id=upload_id).update(expires_at=timezone.now() - timedelta(minutes=1))
    expired = _job(client, upload_id, catalog["wayfarer"])
    assert expired.status_code == 410 and expired.json()["error"]["code"] == "EXPIRED"
    assert vton.expire() == {"uploads": 1, "results": 0}
    upload = VtonUpload.objects.get(public_id=upload_id)
    assert upload.status == "DELETED"
    assert setup["s3"].list_objects_v2(Bucket=storage.bucket_name("private-uploads")).get("KeyCount") == 0
    TryOnResult.objects.update(expires_at=timezone.now() - timedelta(minutes=1))
    assert vton.expire()["results"] == 0  # already removed with its photo
    assert TryOnJob.objects.get(public_id=job["id"]).status == "EXPIRED"


def test_P8_other_people_get_404_and_owners_can_delete(client, setup, catalog):  # noqa: F811
    upload_id = _upload(client, setup["s3"], jpeg())["id"]
    job = _job(client, upload_id, catalog["aviator"]).json()
    result = client.get(f"{API}/tryon/jobs/{job['id']}").json()["result"]["id"]
    stranger = client.__class__()
    stranger.post(f"{API}/guest/session", {}, content_type=JSON)
    for method, url in (
        ("get", f"/tryon/jobs/{job['id']}"),
        ("get", f"/tryon/uploads/{upload_id}"),
        ("delete", f"/tryon/results/{result}"),
        ("delete", f"/tryon/uploads/{upload_id}"),
    ):
        assert getattr(stranger, method)(f"{API}{url}").status_code == 404, url
    assert client.delete(f"{API}/tryon/results/{result}").status_code == 204
    assert TryOnJob.objects.get().status == "EXPIRED"
    assert setup["s3"].list_objects_v2(Bucket=storage.bucket_name("private-results")).get("KeyCount") == 0
    assert client.delete(f"{API}/tryon/uploads/{upload_id}").status_code == 204
    history = client.get(f"{API}/me/tryon-history")
    assert history.status_code == 200 and history.json() == []


def test_P8_switch_off_disables_the_endpoints_but_not_deleting(client, setup, catalog):  # noqa: F811
    upload_id = _upload(client, setup["s3"], jpeg())["id"]
    switch = Switch.objects.get(name=vton.SWITCH)
    switch.active = False
    switch.save()
    cache.clear()  # waffle flushes its cache on commit, which a test transaction never reaches
    for response in (
        client.post(f"{API}/tryon/uploads", {"content_type": "image/jpeg", "bytes": 10}, content_type=JSON),
        _job(client, upload_id, catalog["aviator"]),
        client.get(f"{API}/tryon/uploads/{upload_id}"),
    ):
        assert response.status_code == 503 and response.json()["error"]["code"] == "FEATURE_DISABLED"
    assert client.delete(f"{API}/tryon/uploads/{upload_id}").status_code == 204
    pdp = client.get(f"/p/{catalog['aviator'].slug}/").content.decode()
    assert "data-photo-tryon" not in pdp  # the UI hides the call to action


def test_P8_admission_control_turns_away_free_users_when_busy(client, setup, catalog):  # noqa: F811
    upload_id = _upload(client, setup["s3"], jpeg())["id"]
    row = vton.settings_row()
    row.queue_wait_limit_seconds, row.expected_gpu_seconds = 5, Decimal("10")
    row.save()
    frame = catalog["frame"]
    TryOnJob.objects.create(
        subject_type="USER",
        subject_id=0,
        upload=VtonUpload.objects.get(),
        product=frame,
        variant=frame.variants.first(),
        garment_type="TOP",
        idempotency_key="x",
    )
    busy = _job(client, upload_id, catalog["aviator"])
    assert busy.status_code == 503 and busy.json()["error"]["details"]["reason"] == "busy"


def test_P8_console_queue_and_settings(client, setup, catalog):  # noqa: F811
    upload_id = _upload(client, setup["s3"], jpeg())["id"]
    _job(client, upload_id, catalog["aviator"])
    admin = User.objects.create_superuser("root@example.com", password="x" * 12)
    sign_in_staff(client, admin)
    page = client.get("/control/tryon/photo/").content.decode()
    assert "fake-vton@1" in page and "X-Amz" not in page  # metadata only, never a picture
    assert client.get("/control/settings/photo-tryon/").status_code == 200


def test_P8_T09_product_page_offers_photo_tryon_and_the_page_carries_the_guide(client, setup, catalog):  # noqa: F811
    product = catalog["aviator"]
    pdp = client.get(f"/p/{product.slug}/").content.decode()
    assert "data-photo-tryon" in pdp and f"/p/{product.slug}/photo/" in pdp
    page = client.get(f"/p/{product.slug}/photo/").content.decode()
    assert "data-photo-begin" in page and "data-photo-age" in page and "pose_landmarker_lite.task" in page
    assert '"max_height": 0.9' in page and '"hold_seconds": 1.5' in page and "Style preview" in page
    Category.objects.filter(pk=catalog["sunglasses"].pk).update(garment_type="NONE")
    assert client.get(f"/p/{product.slug}/photo/")["Location"] == f"/p/{product.slug}/"


def test_P8_T12_golden_set_writes_a_scoring_sheet_and_keeps_nothing(setup, tmp_path, monkeypatch):
    from django.core.management import call_command

    from apps.tryon.management.commands import vton_golden

    monkeypatch.setattr(vton_golden, "SHEET_DIR", tmp_path / "sheets")
    (tmp_path / "person.jpg").write_bytes(jpeg())
    (tmp_path / "dress.jpg").write_bytes(jpeg((600, 800)))
    (tmp_path / "manifest.csv").write_text(
        "case,person_file,garment_file,garment_type\nc1,person.jpg,dress.jpg,FULL_BODY\n"
    )
    call_command("vton_golden", manifest=str(tmp_path / "manifest.csv"), images=str(tmp_path),
                 results=str(tmp_path / "out"), stdout=io.StringIO())  # fmt: skip
    sheet = next((tmp_path / "sheets").glob("golden-*.csv")).read_text()
    assert "c1,FULL_BODY,fake-vton@1,ok" in sheet and "realism_1_5" in sheet and "person" not in sheet
    assert (tmp_path / "out" / "c1-result.jpg").exists()
    for purpose in ("private-uploads", "private-results"):
        assert setup["s3"].list_objects_v2(Bucket=storage.bucket_name(purpose)).get("KeyCount") == 0


def test_gemini_provider_makes_the_picture_and_the_key_is_set_in_the_console(client, setup, catalog, monkeypatch):  # noqa: F811
    import base64
    import json

    from django.db import models

    from apps.core import crypto
    from apps.tryon.providers import gemini

    sent: dict = {}

    class Reply(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        sent.update(url=request.full_url, key=request.get_header("X-goog-api-key"), body=json.loads(request.data))
        picture = base64.b64encode(jpeg((640, 960))).decode()
        return Reply(
            json.dumps(
                {
                    "candidates": [
                        {
                            "content": {
                                "parts": [{"text": "here"}, {"inlineData": {"mimeType": "image/png", "data": picture}}]
                            }
                        }
                    ]
                }
            ).encode()
        )

    monkeypatch.setattr(gemini.urllib.request, "urlopen", fake_urlopen)
    admin = User.objects.create_superuser("root@example.com", password="x" * 12)
    sign_in_staff(client, admin)
    row = vton.settings_row()
    numbers = [f.name for f in row._meta.fields if isinstance(f, models.IntegerField | models.DecimalField)]
    form = {name: str(getattr(row, name)) for name in numbers if name != "id"}
    form.update(
        enabled="on",
        provider="GEMINI",
        gemini_model="gemini-3.1-flash-image",
        gemini_prompt="Put the {garment_type} on the person.",
    )
    client.post("/control/settings/photo-tryon/", form | {"gemini_api_key": "AIza-test-key"})
    assert vton.settings_row().provider == "GPU_SERVICE"  # ADR-040: switching on an unlicensed model is refused
    client.post("/control/settings/photo-tryon/", form)
    assert vton.settings_row().provider == "GPU_SERVICE"  # Gemini without a key is refused
    ModelRegistryEntry.objects.filter(name="fake-vton").update(is_active=False)
    ModelRegistryEntry.objects.create(purpose="VTON", name="gemini-3.1-flash-image", version="api",
                                      code_licence="Gemini API terms", weights_licence="Gemini API terms",
                                      commercial_allowed=True, is_active=True)  # fmt: skip
    client.post("/control/settings/photo-tryon/", form | {"gemini_api_key": "AIza-test-key"})
    row = vton.settings_row()
    assert row.provider == "GEMINI" and crypto.decrypt(row.gemini_api_key_encrypted) == "AIza-test-key"
    assert "AIza-test-key" not in client.get("/control/settings/photo-tryon/").content.decode()  # write-only

    user = User.objects.get(email="ada@example.com")
    client.force_login(user)
    upload = _upload(client, setup["s3"], jpeg())["id"]
    done = client.get(f"{API}/tryon/jobs/{_job(client, upload, catalog['aviator']).json()['id']}").json()
    assert done["status"] == "SUCCEEDED", done
    assert sent["url"].endswith("/models/gemini-3.1-flash-image:generateContent") and sent["key"] == "AIza-test-key"
    parts = sent["body"]["contents"][0]["parts"]
    assert parts[0]["text"] == "Put the full body on the person." and len(parts) == 3  # prompt + person + garment
    job = TryOnJob.objects.get()
    assert (job.provider, job.model_version) == ("gemini", "gemini-3.1-flash-image@api")
