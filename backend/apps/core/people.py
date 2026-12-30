"""People in a picture: MediaPipe PoseLandmarker on the CPU (docs/13 §9: person detection for image classification
and upload validation only). Used by the product-image classifier and the photo try-on upload check."""

import hashlib
import os
from pathlib import Path

import numpy as np
import requests
from django.conf import settings
from PIL import Image

POSE_MODEL_URL = (
    "https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/1/"
    "pose_landmarker_lite.task"
)
POSE_MODEL_SHA256 = "59929e1d1ee95287735ddd833b19cf4ac46d29bc7afddbbf6753c459690d574a"


def _poses(image: Image.Image, num_poses: int) -> list:
    os.environ.setdefault("GLOG_minloglevel", "2")  # MediaPipe's native INFO/WARNING lines flood worker logs
    from mediapipe import Image as MpImage
    from mediapipe import ImageFormat
    from mediapipe.tasks.python import BaseOptions, vision

    options = vision.PoseLandmarkerOptions(
        base_options=BaseOptions(model_asset_path=str(ensure_pose_model())),
        running_mode=vision.RunningMode.IMAGE,
        num_poses=num_poses,
    )
    # A landmarker per image (~0.1 s); a cached one breaks at interpreter exit.
    with vision.PoseLandmarker.create_from_options(options) as landmarker:
        rgb = image.convert("RGB")
        result = landmarker.detect(MpImage(image_format=ImageFormat.SRGB, data=np.ascontiguousarray(rgb)))
    return result.pose_landmarks


def count_people(image: Image.Image) -> int:
    """0, 1 or 2 (two or more)."""
    return len(_poses(image, 2))


SIDE_SHOULDER_GAP = 0.04  # shoulders closer than this share of the picture width: a side view


def person_view(image: Image.Image) -> str:
    """ADR-040: which way the one person in a product photo faces — "FRONT", "BACK", "SIDE" or "" (no person).
    Facing the camera, the person's left shoulder (landmark 11) is on the picture's right; seen from behind it is on
    the left. Checked on the imported catalogue: the only back photo was the only one with the order reversed."""
    poses = _poses(image, 1)
    if not poses:
        return ""
    left, right = poses[0][11], poses[0][12]
    if abs(left.x - right.x) < SIDE_SHOULDER_GAP:
        return "SIDE"
    return "FRONT" if left.x > right.x else "BACK"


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
