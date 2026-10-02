"""gpu_service contract (ADR-015): signed requests only; signed URL in → model → signed URL out."""

import hashlib
import hmac
import json
import os
import time

os.environ["GPU_FAKE"] = "1"
os.environ["GPU_SHARED_SECRET"] = "s" * 40  # test-only

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from app import main  # noqa: E402

SECRET = os.environ["GPU_SHARED_SECRET"]


def _signed(body: dict, *, stamp: int | None = None, secret: str = SECRET) -> tuple[bytes, dict]:
    raw = json.dumps(body).encode()
    stamp = stamp or int(time.time())
    signature = hmac.new(secret.encode(), f"{stamp}.".encode() + raw, hashlib.sha256).hexdigest()
    return raw, {"X-GPU-Timestamp": str(stamp), "X-GPU-Signature": signature, "Content-Type": "application/json"}


@pytest.fixture
def client(monkeypatch):
    stored: dict[str, bytes] = {}
    monkeypatch.setattr(main, "fetch", lambda url: b"image-bytes")
    monkeypatch.setattr(main, "put", lambda target, data, content_type: stored.__setitem__(str(target.url), data))
    test_client = TestClient(main.app)
    test_client.stored = stored  # type: ignore[attr-defined]
    return test_client


def test_signed_request_runs_the_model_and_writes_the_output(client):
    raw, headers = _signed(
        {"input_url": "https://storage.test/in.jpg", "output": {"url": "https://storage.test/out.png"}}
    )
    response = client.post("/v1/bg-remove", content=raw, headers=headers)
    assert response.status_code == 200 and response.json()["model"] == "fake-bg_removal"
    assert client.stored["https://storage.test/out.png"] == b"image-bytes"


def test_unsigned_stale_or_forged_requests_are_refused(client):
    body = {"input_url": "https://storage.test/in.jpg", "output": {"url": "https://storage.test/o.glb"}}
    raw, headers = _signed(body)
    assert client.post("/v1/image-to-3d", content=raw).status_code == 401
    assert client.post("/v1/image-to-3d", content=raw, headers={**headers, "X-GPU-Signature": "x"}).status_code == 401
    raw, headers = _signed(body, stamp=int(time.time()) - 600)
    assert client.post("/v1/image-to-3d", content=raw, headers=headers).status_code == 401
    raw, headers = _signed(body, secret="t" * 40)
    assert client.post("/v1/image-to-3d", content=raw, headers=headers).status_code == 401
    assert client.stored == {}


def test_healthz_lists_the_loaded_models(client):
    raw, headers = _signed({})
    models = client.request("GET", "/healthz", content=raw, headers=headers).json()["models"]
    assert {m["purpose"] for m in models} == {"BG_REMOVAL", "IMAGE_TO_3D", "VTON"}
