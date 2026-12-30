"""Shared HTTP plumbing for the hosted photo try-on APIs (ADR-039). Errors map onto InferenceError codes the job
runner already understands; result downloads are only accepted from the provider's own hosts."""

import base64
import io
import json
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from PIL import Image

from apps.core import storage

from .base import InferenceError, StorageRef

RETRYABLE = (429, 500, 502, 503, 504)


def read(ref: StorageRef) -> bytes:
    return storage.client().get_object(Bucket=storage.bucket_name(ref.purpose), Key=ref.key)["Body"].read()


def data_url(data: bytes) -> str:
    mime = Image.open(io.BytesIO(data)).get_format_mimetype() or "image/jpeg"
    return f"data:{mime};base64,{base64.b64encode(data).decode()}"


def request_json(url: str, *, headers: dict, body: dict | None = None, timeout: int) -> dict:
    """POST (with a JSON body) or GET; returns the decoded JSON answer."""
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(  # noqa: S310 - fixed https provider endpoints
        url, data=data, method="POST" if body is not None else "GET",
        headers={"Content-Type": "application/json", "Accept": "application/json", **headers},
    )  # fmt: skip
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
            return json.loads(response.read() or b"{}")
    except urllib.error.HTTPError as error:
        detail = error.read()[:300].decode(errors="replace")
        raise InferenceError("PROVIDER_DOWN" if error.code in RETRYABLE else "INVALID_INPUT", detail) from error
    except TimeoutError as error:
        raise InferenceError("TIMEOUT") from error
    except (urllib.error.URLError, ConnectionError, OSError, ValueError) as error:
        raise InferenceError("PROVIDER_DOWN", str(error)[:300]) from error


def download(url: str, *, hosts: tuple[str, ...], timeout: int) -> bytes:
    """A result picture from the provider's CDN: https only, host must end with one of `hosts` (no open fetches)."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not any(
        parts.hostname == h or (parts.hostname or "").endswith("." + h) for h in hosts
    ):
        raise InferenceError("MODEL_ERROR", "result url outside the provider's hosts")
    try:
        with urllib.request.urlopen(url, timeout=timeout) as response:  # noqa: S310 - checked above
            return response.read(40 * 1024 * 1024)
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        raise InferenceError("PROVIDER_DOWN", str(error)[:300]) from error


def decode_data(value: str) -> bytes:
    """Raw base64 or a data: URI."""
    return base64.b64decode(value.split(",", 1)[1] if value.startswith("data:") else value)


def save_jpeg(output: StorageRef, picture: bytes) -> None:
    image = Image.open(io.BytesIO(picture)).convert("RGB")
    out = io.BytesIO()
    image.save(out, "JPEG", quality=92)
    storage.client().put_object(Bucket=storage.bucket_name(output.purpose), Key=output.key, Body=out.getvalue(),
                                ContentType=output.content_type or "image/jpeg")  # fmt: skip
