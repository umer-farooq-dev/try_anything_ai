"""Product images (P3-T09): polite download, safe decode, size, classifier v1, optional stored copy.

Classifier v1 (rules, CPU, docs/phases/phase-03):
  people found by MediaPipe PoseLandmarker (num_poses=2): 1 → ON_MODEL, 2 → MULTI_ITEM;
  else a plain border (≥ 90% of border pixels one colour) → CLEAN_PRODUCT, or MULTI_ITEM when the subject is
  several separate shapes; else short side < 800 px → DETAIL; else UNKNOWN.
"""

import hashlib
import io
import ipaddress
import os
import socket
import time
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import numpy as np
import requests
from django.conf import settings
from PIL import Image, ImageOps

from apps.catalog.enums import ImageClass
from apps.core import storage
from apps.core.exceptions import RetryableError

from .adapters.base import USER_AGENT

MAX_IMAGE_BYTES = 20 * 1024 * 1024
MAX_PIXELS = 40_000_000  # docs/09: refuse decompression bombs before decoding
FORMATS = ["JPEG", "PNG", "WEBP", "GIF"]
MIN_SIDE = 800
BORDER_UNIFORMITY = 0.9
POSE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/"
    "pose_landmarker_lite.task"
)
POSE_MODEL_SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"


class MediaError(Exception):
    """`gone` (removed at the source), `busy` (429/5xx: next run), `blocked_address`, `too_large`, `not_an_image`."""

    def __init__(self, code: str, status: int = 0):
        self.code, self.status = code, status
        super().__init__(code)


@dataclass
class ImageFile:
    sha256: str
    width: int
    height: int
    image_class: str
    jpeg: bytes  # re-encoded copy without metadata, stored only when the policy allows storing


# --- Download (docs/09: no internal addresses, size-capped, our honest user agent)


def _public_host(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise MediaError("blocked_address")
    try:
        addresses = {str(info[4][0]) for info in socket.getaddrinfo(parts.hostname, parts.port or 443)}
    except OSError as exc:
        raise RetryableError("image host unreachable") from exc
    # ponytail: resolved here, resolved again by requests (DNS rebinding window); pin the IP if that matters
    if not all(ipaddress.ip_address(address.split("%")[0]).is_global for address in addresses):
        raise MediaError("blocked_address")


def download(url: str, *, delay_s: float = 0) -> tuple[bytes, int]:
    """GET one image, following at most 3 redirects, each to a public address. → (body, status)."""
    time.sleep(delay_s)  # the source's politeness delay applies to image requests too (ADR-011)
    site = os.environ.get("PUBLIC_SITE_URL", "https://tryanything.example").rstrip("/")
    for _ in range(4):
        _public_host(url)
        try:
            response = requests.get(
                url, headers={"User-Agent": USER_AGENT.format(site=site)}, timeout=(10, 60),
                stream=True, allow_redirects=False,
            )  # fmt: skip
        except requests.RequestException as exc:
            raise RetryableError("image unreachable") from exc
        with response:
            status = response.status_code
            if status in (301, 302, 303, 307, 308) and response.headers.get("Location"):
                url = urljoin(url, response.headers["Location"])
                continue
            if status == 429 or status >= 500:
                raise MediaError("busy", status)  # tried again next run; 429s count towards auto-pause
            if status >= 300:
                raise MediaError("gone", status)
            body = bytearray()
            for chunk in response.iter_content(chunk_size=1 << 16):
                body += chunk
                if len(body) > MAX_IMAGE_BYTES:
                    raise MediaError("too_large", status)
            return bytes(body), status
    raise MediaError("gone", 310)


# --- Decode and classify


def read_image(body: bytes) -> ImageFile:
    try:
        with Image.open(io.BytesIO(body), formats=FORMATS) as image:
            if image.width * image.height > MAX_PIXELS:
                raise MediaError("too_large")
            rgb = ImageOps.exif_transpose(image).convert("RGB")
    except (OSError, ValueError, Image.DecompressionBombError) as exc:
        raise MediaError("not_an_image") from exc
    out = io.BytesIO()
    rgb.save(out, "JPEG", quality=88, optimize=True)  # re-encoded: no EXIF, no polyglot payload
    return ImageFile(
        sha256=hashlib.sha256(body).hexdigest(),
        width=rgb.width,
        height=rgb.height,
        image_class=classify(rgb, people=count_people(rgb)),
        jpeg=out.getvalue(),
    )


def classify(image: Image.Image, *, people: int) -> str:
    if people:
        return ImageClass.MULTI_ITEM if people > 1 else ImageClass.ON_MODEL
    small = np.asarray(image.resize((128, 128)), dtype=np.int16)
    border = np.concatenate([small[:3].reshape(-1, 3), small[-3:].reshape(-1, 3),
                             small[:, :3].reshape(-1, 3), small[:, -3:].reshape(-1, 3)])  # fmt: skip
    background = np.median(border, axis=0)
    if (np.abs(border - background).max(axis=1) <= 16).mean() >= BORDER_UNIFORMITY:
        foreground = np.abs(small - background).max(axis=2) > 32
        return ImageClass.MULTI_ITEM if _regions(foreground) > 1 else ImageClass.CLEAN_PRODUCT
    return ImageClass.DETAIL if min(image.size) < MIN_SIDE else ImageClass.UNKNOWN


def _regions(mask: np.ndarray) -> int:
    """Separate shapes along the wider axis: runs of occupied columns (or rows) split by empty gaps.
    ponytail: projection count, not true connected components; misses items stacked diagonally."""

    def runs(occupied: np.ndarray) -> int:
        edges = np.diff(np.concatenate([[0], occupied.astype(np.int8), [0]]))
        starts, ends = np.flatnonzero(edges == 1), np.flatnonzero(edges == -1)
        return int(((ends - starts) >= 4).sum())  # ignore specks narrower than ~3%

    return max(runs(mask.sum(axis=0) >= 2), runs(mask.sum(axis=1) >= 2))


def count_people(image: Image.Image) -> int:
    os.environ.setdefault("GLOG_minloglevel", "2")  # MediaPipe's native INFO/WARNING lines flood worker logs
    from mediapipe import Image as MpImage
    from mediapipe import ImageFormat
    from mediapipe.tasks.python import BaseOptions, vision

    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(ensure_pose_model())),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=2,
    )
    # A landmarker per image (~0.1 s, small next to the politeness delay); a cached one breaks at interpreter exit.
    with vision.PoseLandmarker.create_from_options(options) as landmarker:
        result = landmarker.detect(MpImage(image_format=ImageFormat.SRGB, data=np.ascontiguousarray(image)))
    return len(result.pose_landmarks)


def ensure_pose_model() -> Path:
    """The pinned model file; downloaded once and refused unless its hash matches."""
    path = Path(settings.POSE_MODEL_PATH)
    if path.exists() and hashlib.sha256(path.read_bytes()).hexdigest() == POSE_MODEL_SHA256:
        return path
    body = requests.get(POSE_MODEL_URL, timeout=(10, 120)).content
    if hashlib.sha256(body).hexdigest() != POSE_MODEL_SHA256:
        raise RuntimeError("pose model hash mismatch")
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    partial.write_bytes(body)
    partial.replace(path)
    return path


# --- Stored copy (ADR-008 public-assets), only where the policy allows storing


def store_copy(public_id: str, jpeg: bytes) -> str:
    key = storage.object_key("public-assets", public_id, "jpg")
    storage.client().put_object(
        Bucket=storage.bucket_name("public-assets"), Key=key, Body=jpeg, ContentType="image/jpeg"
    )
    return key
