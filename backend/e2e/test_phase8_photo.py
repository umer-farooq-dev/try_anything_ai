"""Phase 8 E2E (P8-T09): the dress photo page in Chromium with a fake camera. The pose model really loads in the
browser worker from our static files and the guide answers; nothing is uploaded before the shopper takes a photo
and chooses "Use this photo", and the page raises no Content-Security-Policy error."""

import re

import pytest
from playwright.sync_api import expect
from waffle.models import Switch

from apps.accounts.models import ConsentPolicy
from apps.catalog.models import Category
from apps.catalog.tests.test_public_api import catalog  # noqa: F401 - fixture
from apps.tryon import vton
from apps.tryon.models import VtonUpload

pytestmark = [pytest.mark.e2e, pytest.mark.usefixtures("committed_db")]
# The fake camera shows a test pattern, not a person: a running pose tracker answers with "whole body".
GUIDES = re.compile("Step back so your whole body is in view|Only one person")


@pytest.fixture
def page(browser_type):
    browser = browser_type.launch(args=["--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"])
    context = browser.new_context(permissions=["camera"])
    yield context.new_page()
    context.close()
    browser.close()


def test_P8_T09_capture_guide_runs_in_the_browser_and_uploads_nothing(live_server, page, catalog,  # noqa: F811
                                                                      csp_violations):  # fmt: skip
    Switch.objects.update_or_create(name=vton.SWITCH, defaults={"active": True})
    Category.objects.filter(pk=catalog["sunglasses"].pk).update(garment_type="FULL_BODY")
    ConsentPolicy.objects.create(purpose="PHOTO_UPLOAD", version="2026-10")
    page.context.route("https://cdn.example/**", lambda route: route.fulfill(status=204))
    sent: list[str] = []
    page.on("request", lambda request: sent.append(f"{request.method} {request.url}"))

    product = catalog["aviator"]
    page.goto(f"{live_server.url}/p/{product.slug}/")
    page.locator("a[data-photo-tryon]").click()
    page.wait_for_url(f"**/p/{product.slug}/photo/")
    page.locator("[data-photo-begin]").click()
    expect(page.locator("[data-photo-status]")).to_have_text("Please confirm you are 18 or older.")
    page.locator("[data-photo-age]").check()
    page.locator("[data-photo-begin]").click()
    page.locator(".modal [data-accept]").click()  # PHOTO_UPLOAD consent sheet
    page.locator("[data-photo-stage]:not(.d-none)").wait_for()
    expect(page.locator("[data-photo-guide]")).to_have_text(GUIDES, timeout=60_000)
    page.locator("[data-photo-cancel]").click()

    assert not VtonUpload.objects.exists()
    assert not [r for r in sent if r.startswith("PUT ") or "/tryon/uploads" in r]
    assert csp_violations == []
