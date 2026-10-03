"""FakeInferenceProvider (P6-T02): deterministic outputs written straight to storage, for the automated tests only
(test settings). The 3D output is a small glasses-like mesh; background removal makes near-white pixels clear."""

import io

import numpy as np
import trimesh
from PIL import Image

from apps.core import storage

from .base import InferenceError, InferenceProvider, InferenceResult

FAKE_MODELS = {
    "BG_REMOVAL": ("fake-rembg", "1", "fake-bg"),
    "IMAGE_TO_3D": ("fake-3d", "1", "fake-3d"),
    "VTON": ("fake-vton", "1", "fake-vton"),
}


def fake_glb(width_m: float = 0.2) -> bytes:
    """A front plate with two temples, not to real scale (the pipeline scales it)."""
    front = trimesh.creation.box(extents=[width_m, width_m * 0.3, width_m * 0.05])
    temples = []
    for side in (-1, 1):
        temple = trimesh.creation.box(extents=[width_m * 0.03, width_m * 0.03, width_m * 0.8])
        temple.apply_translation([side * width_m * 0.48, width_m * 0.1, -width_m * 0.42])
        temples.append(temple)
    parts = [front, *temples]
    for part in parts:
        part.visual.vertex_colors = np.tile([30, 30, 30, 255], (len(part.vertices), 1))
    return trimesh.Scene(parts).export(file_type="glb")


class FakeInferenceProvider(InferenceProvider):
    name = "fake"
    fail_with: str | None = None  # tests: make the next calls fail with this InferenceError code
    calls: list[str] = []

    @classmethod
    def reset(cls) -> None:
        cls.fail_with, cls.calls = None, []

    def _result(self, purpose: str) -> InferenceResult:
        name, version, checksum = FAKE_MODELS[purpose]
        return InferenceResult(model=name, model_version=version, checksum=checksum, gpu_seconds=1.5)

    def _write(self, output, data: bytes) -> None:
        storage.client().put_object(Bucket=storage.bucket_name(output.purpose), Key=output.key, Body=data,
                                    ContentType=output.content_type)  # fmt: skip

    def _guard(self, call: str) -> None:
        self.calls.append(call)
        if self.fail_with:
            raise InferenceError(self.fail_with)

    def remove_background(self, *, source, output) -> InferenceResult:
        self._guard("bg")
        data = storage.client().get_object(Bucket=storage.bucket_name(source.purpose), Key=source.key)["Body"].read()
        image = Image.open(io.BytesIO(data)).convert("RGBA")
        pixels = np.asarray(image).copy()
        pixels[..., 3] = np.where(pixels[..., :3].min(axis=2) > 235, 0, 255)  # white studio background → clear
        out = io.BytesIO()
        Image.fromarray(pixels).save(out, "PNG")
        self._write(output, out.getvalue())
        return self._result("BG_REMOVAL")

    def image_to_3d(self, *, source, output, seed=0) -> InferenceResult:
        self._guard("3d")
        self._write(output, fake_glb())
        return self._result("IMAGE_TO_3D")

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        self._guard("vton")
        data = storage.client().get_object(Bucket=storage.bucket_name(person.purpose), Key=person.key)["Body"].read()
        self._write(output, data)
        return self._result("VTON")

    def health(self) -> dict:
        return {"ok": True, "models": [{"purpose": p, "name": n, "version": v, "checksum": c}
                                       for p, (n, v, c) in FAKE_MODELS.items()]}  # fmt: skip
