import io

import pytest
from PIL import Image

from apps.ingestion import media
from apps.ingestion.tests.factories import make_feed_source


def png(size=(600, 400), boxes=((200, 120, 400, 280),)) -> bytes:
    """A product shot on white: black boxes on a plain background."""
    image = Image.new("RGB", size, "white")
    for box in boxes:
        image.paste((20, 20, 20), box)
    out = io.BytesIO()
    image.save(out, "PNG")
    return out.getvalue()


@pytest.fixture
def feed(monkeypatch):
    """The source's feed as served; tests replace `feed["body"]`."""
    from apps.ingestion.adapters import base as adapter_base
    from apps.ingestion.tests.test_runs import FEED

    served = {"body": FEED}
    monkeypatch.setattr(adapter_base, "download", lambda source: (served["body"], 200, {}))
    return served


@pytest.fixture
def source():
    return make_feed_source()


@pytest.fixture(autouse=True)
def images(monkeypatch):
    """No image request leaves a test: every image is a small product shot, and nobody is in it."""
    served = {"body": png(), "status": 200}

    def download(url, *, delay_s=0):
        if isinstance(served["body"], Exception):
            raise served["body"]
        return served["body"], served["status"]

    monkeypatch.setattr(media, "download", download)
    monkeypatch.setattr(media, "count_people", lambda image: 0)
    return served
