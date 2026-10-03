"""Phase 7 E2E (P7-T12): a full live try-on session in Chromium with a fake camera. The tracker really loads in the
browser (MediaPipe wasm + face model from our static files); the network is watched the whole time: no request
body over 2 KB except analytics events, no image upload, no landmark or matrix data.
The published GLB is served by a Playwright route, so nothing leaves the machine."""

import json
import re

import pytest
from django.apps import apps
from django.utils import timezone
from playwright.sync_api import expect

from apps.accounts.enums import ConsentPurpose
from apps.accounts.models import ConsentPolicy
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.subscriptions.models import UsageCounter
from apps.tryon.models import TryOnSession

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("committed_db")]
GUIDES = re.compile("Look at the camera|Find more light|Come a little closer|Move back a little|Center your face")


@pytest.fixture
def page(browser_type):
    """Its own Chromium with a fake camera (the shared session browser has none)."""
    browser = browser_type.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    context = browser.new_context(permissions=["camera"])
    yield context.new_page()
    context.close()
    browser.close()


def _textured_glb() -> bytes:
    """A frame with an embedded PNG texture: GLTFLoader reads it through a blob: URL (needs CSP connect-src blob:)."""
    import io

    import numpy as np
    import trimesh
    from PIL import Image

    frame = trimesh.creation.box(extents=[0.142, 0.045, 0.01])
    image = io.BytesIO()
    Image.new("RGB", (8, 8), (30, 30, 30)).save(image, "PNG")
    uv = np.column_stack([frame.vertices[:, 0] / 0.142 + 0.5, frame.vertices[:, 1] / 0.045 + 0.5])
    frame.visual = trimesh.visual.TextureVisuals(uv=uv, image=Image.open(image))
    return frame.export(file_type="glb")


def _publish(product, mode):
    """A published glasses try-on — a 3D model (Phase 6) or a 2D cut-out (Phase 9) — without running the factory."""
    asset = apps.get_model("assets", "TryOnAsset").objects.create(product=product, kind="GLASSES", mode=mode,
                                                                   status="LIVE")  # fmt: skip
    calibration = {
        "anchor": "NOSE_BRIDGE",
        "real_width_mm": 142,
        "scale_factor": 1.0,
        "offset_m": [0, 0, 0],
        "rotation_deg": [0, 0, 0],
        "occluder": "HEAD_V1",
        "lod": {"mobile": "low", "desktop": "high"},
    }
    version = apps.get_model("assets", "AssetVersion").objects.create(
        asset=asset, version=1, origin="MANUAL_UPLOAD", state="PUBLISHED", calibration=calibration,
        format="SPRITE" if mode == "LIVE_2D" else "GLB", dimensions_mm={"width": 142, "height": 50, "depth": 0},
        public_high_key="e2e/high.glb", public_low_key="e2e/low.glb", public_sprite_key="e2e/sprite.png",
        published_at=timezone.now(),
    )  # fmt: skip
    asset.active_version = version
    asset.save()
    product.tryon_mode = mode
    product.save()


def _sprite() -> bytes:
    import io

    from PIL import Image

    image = io.BytesIO()
    Image.new("RGBA", (284, 100), (20, 20, 20, 200)).save(image, "PNG")
    return image.getvalue()


@pytest.mark.parametrize("mode", ["LIVE_3D", "LIVE_2D"])
def test_P7_T12_live_session_sends_no_picture(live_server, page, catalog, csp_violations, mode):  # noqa: F811
    aviator = catalog["aviator"]
    _publish(aviator, mode)
    page.context.route("**/e2e/sprite.png", lambda route: route.fulfill(body=_sprite(), content_type="image/png"))
    ConsentPolicy.objects.create(purpose=ConsentPurpose.CAMERA_LIVE, version="2026-10")
    glb = _textured_glb()
    page.context.route("**/e2e/*.glb", lambda route: route.fulfill(body=glb, content_type="model/gltf-binary"))
    page.context.route("https://cdn.example/**", lambda route: route.fulfill(status=204))

    sent: list[dict] = []

    def watch(request):
        body = request.post_data_buffer or b""
        sent.append({"url": request.url, "method": request.method, "bytes": len(body),
                     "type": request.headers.get("content-type", ""), "body": body[:4096]})  # fmt: skip

    page.on("request", watch)

    page.goto(f"{live_server.url}/p/{aviator.slug}/")
    page.locator("a[data-tryon-cta]").click()
    page.wait_for_url(f"**/p/{aviator.slug}/try/")
    page.locator("[data-tryon-begin]").click()
    page.locator(".modal [data-accept]").click()  # CAMERA_LIVE consent sheet
    page.locator("[data-tryon-stage]:not(.d-none)").wait_for()
    # The tracker runs in the browser: once it answers, the guide asks the (faceless) fake camera to look at it.
    expect(page.locator("[data-tryon-guide]")).to_have_text(GUIDES, timeout=60_000)
    page.locator("[data-tryon-stop]").click()
    page.wait_for_url(f"**/p/{aviator.slug}/")

    session = TryOnSession.objects.get()
    assert session.status == "ABANDONED" and session.rendered_at is None
    assert UsageCounter.objects.get(feature__key="TRYON_LIVE").reserved == 0  # released: nothing was shown

    for request in sent:
        assert not request["type"].startswith(("image/", "video/", "multipart/")), request["url"]
        if "/api/v1/events/batch" in request["url"]:
            continue
        assert request["bytes"] <= 2048, request["url"]
        if request["bytes"]:
            text = request["body"].decode("utf-8", "replace")
            assert "landmark" not in text and "matrix" not in text, request["url"]
            json.loads(text)  # only small JSON bodies
    assert any("/api/v1/tryon/sessions" in r["url"] for r in sent)
    assert not [v for v in csp_violations if "Content Security Policy" in v], csp_violations
