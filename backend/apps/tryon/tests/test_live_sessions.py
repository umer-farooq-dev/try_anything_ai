"""P7 acceptance (phase-07.md): sessions reserve/commit/release exactly once, consent first, tryon-config for the
live engine, alignment reports without images, and the console pages."""

import uuid
from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.utils import timezone

from apps.accounts.enums import ConsentPurpose
from apps.accounts.models import ConsentPolicy
from apps.assets.tests.test_asset_factory import _approve_and_publish, _generate
from apps.subscriptions.enums import LedgerEntry
from apps.subscriptions.models import UsageCounter, UsageLedger
from apps.tryon import services
from apps.tryon.models import AlignmentReport, DeviceCheck, TryOnSession
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()


@pytest.fixture
def live(glasses, registry, reviewer):
    _approve_and_publish(_generate(glasses).result_version, reviewer)
    glasses.refresh_from_db()
    ConsentPolicy.objects.create(purpose=ConsentPurpose.CAMERA_LIVE, version="2026-10")
    return glasses


@pytest.fixture
def guest(client):
    client.post("/api/v1/guest/session", {}, content_type="application/json")
    return client


def _consent(client):
    client.post("/api/v1/me/consents", {"purpose": "CAMERA_LIVE", "granted": True, "policy_version": "2026-10"},
                content_type="application/json")  # fmt: skip


def _start(client, product, key=None):
    return client.post("/api/v1/tryon/sessions", {"product": product.public_id, "device_class": "MOBILE"},
                       content_type="application/json", HTTP_IDEMPOTENCY_KEY=key or str(uuid.uuid4()))  # fmt: skip


def _counter():
    return UsageCounter.objects.get(feature__key="TRYON_LIVE")


def test_P7_T07_camera_consent_comes_first(guest, live):
    assert _start(guest, live).json()["error"]["code"] == "CONSENT_REQUIRED"
    _consent(guest)
    response = _start(guest, live)
    assert response.status_code == 201 and response.json()["status"] == "STARTED"
    assert _counter().reserved == 1


def test_P7_permission_denied_fails_the_session_and_releases(guest, live):
    _consent(guest)
    session = _start(guest, live).json()["id"]
    response = guest.post(f"/api/v1/tryon/sessions/{session}/end",
                          {"status": "FAILED", "failure_reason": "PERMISSION_DENIED"},
                          content_type="application/json")  # fmt: skip
    assert response.json()["status"] == "FAILED"
    counter = _counter()
    assert (counter.reserved, counter.consumed) == (0, 0)
    assert TryOnSession.objects.get(public_id=session).failure_reason == "PERMISSION_DENIED"


def test_P7_first_render_commits_exactly_once(guest, live):
    _consent(guest)
    session = _start(guest, live).json()["id"]
    for _ in range(2):
        assert guest.post(f"/api/v1/tryon/sessions/{session}/rendered", {"startup_ms": 1800},
                          content_type="application/json").json()["status"] == "RENDERED"  # fmt: skip
    guest.post(f"/api/v1/tryon/sessions/{session}/end", {"status": "COMPLETED", "avg_fps": "29.5"},
               content_type="application/json")  # fmt: skip
    assert UsageLedger.objects.filter(entry_type=LedgerEntry.COMMIT).count() == 1
    counter = _counter()
    assert (counter.reserved, counter.consumed) == (0, 1)
    row = TryOnSession.objects.get(public_id=session)
    assert row.status == "COMPLETED" and row.startup_ms == 1800 and str(row.avg_fps) == "29.5"


def test_P7_same_idempotency_key_is_one_session_and_guest_limit_asks_signup(guest, live):
    _consent(guest)
    key = str(uuid.uuid4())
    assert _start(guest, live, key).json()["id"] == _start(guest, live, key).json()["id"]
    for _ in range(2):
        assert _start(guest, live).status_code == 201
    assert _start(guest, live).json()["error"]["code"] == "GUEST_LIMIT_SIGNUP_REQUIRED"  # guest plan: 3


def test_P7_unpublished_product_is_unsupported(guest, glasses):
    ConsentPolicy.objects.create(purpose=ConsentPurpose.CAMERA_LIVE, version="2026-10")
    _consent(guest)
    assert _start(guest, glasses).json()["error"]["code"] == "UNSUPPORTED_PRODUCT"


def test_P7_forgotten_sessions_are_abandoned_and_released(guest, live):
    _consent(guest)
    _start(guest, live)
    TryOnSession.objects.update(started_at=timezone.now() - timedelta(minutes=31))
    assert services.abandon_stale() == 1
    assert TryOnSession.objects.get().status == "ABANDONED" and _counter().reserved == 0


def test_P7_T08_tryon_config_carries_the_live_engine_settings(client, live):
    config = client.get(f"/api/v1/products/{live.public_id}/tryon-config?device=DESKTOP").json()
    assert config["mode"] == "LIVE_3D" and config["tracker"] == "face"
    assert config["tracker_model_url"].endswith("vendor/mediapipe/models/face_landmarker.task")
    assert config["live"]["stable_frames"] == 15 and config["live"]["anchor_points_mm"]["NOSE_BRIDGE"]
    assert config["glb_urls"]["low"].endswith(".glb") and config["glb_urls"]["high"].endswith(".glb")
    assert config["calibration"]["occluder"] == "HEAD_V1"


def test_P7_T11_alignment_report_stores_no_picture(guest, live):
    version = live.tryon_asset.active_version.public_id
    response = guest.post("/api/v1/tryon/alignment-reports",
                          {"asset_version": version, "device_class": "MOBILE", "reason": "TOO_BIG"},
                          content_type="application/json")  # fmt: skip
    assert response.status_code == 201
    report = AlignmentReport.objects.get()
    assert report.reason == "TOO_BIG" and len(report.subject_hash) == 64
    missing = guest.post("/api/v1/tryon/alignment-reports",
                         {"asset_version": "asv_" + "0" * 26, "device_class": "MOBILE", "reason": "SHAKY"},
                         content_type="application/json")  # fmt: skip
    assert missing.status_code == 404


def test_P7_console_settings_report_and_device_matrix(client, live):
    admin = User.objects.create_superuser("root@example.com", password="x" * 12)
    sign_in_staff(client, admin)
    form = {"stable_frames": 20, "min_confidence": "0.6", "fps_floor": 24, "low_fps_seconds": 3,
            "smoothing_min_cutoff": "1.2", "smoothing_beta": "12", "camera_fov_deg": "63", "abandon_minutes": 30,
            "head_size_mm": "150 225 170", "head_centre_mm": "0 10 -45",
            "guide_min_face_share": "0.12", "guide_max_face_share": "0.75", "guide_centre_tolerance": "0.3",
            "guide_min_light": "0.15", "wrist_size_mm": "60 45",
            "finger_width_mm": "18", "face_inset_mm": "8", "earring_hide_yaw_deg": "30", "lens_opacity": "0.7",
            "lens_reflection": "0.1", "anchor_NOSE_BRIDGE": "0 33 53",
            "anchor_EARLOBE_LEFT": "-78 -18 -35",
            "anchor_EARLOBE_RIGHT": "78 -18 -35", "anchor_NECK_BASE": "0 -150 -10"}  # fmt: skip
    assert client.post("/control/assets/live/", form).status_code == 302
    row = services.settings_row()
    assert row.stable_frames == 20 and row.anchor_points["NOSE_BRIDGE"] == [0.0, 33.0, 53.0]
    assert client.get(f"/api/v1/products/{live.public_id}/tryon-config").json()["live"]["stable_frames"] == 20
    assert client.get("/control/assets/live/report/?days=30").status_code == 200
    version = live.tryon_asset.active_version.public_id
    client.post(f"/control/assets/live/versions/{version}/devices/",
                {"device_class": "MOBILE", "device_name": "Pixel 8 / Chrome", "measured_fps": "30",
                 "yaw_60": "on", "hidden_behind_head": "on", "fps_24": "on", "startup_3s": "on", "true_scale": "on",
                 "colour_switch": "on"})  # fmt: skip
    assert DeviceCheck.objects.get().passed is True
    page = client.get(f"/control/assets/live/versions/{version}/devices/").content.decode()
    assert "Pixel 8 / Chrome" in page and "control.live." not in page
