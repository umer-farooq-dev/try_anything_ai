"""ADR-040 staff test mode: a free stand-in for the photo try-on API. It calls no AI service; the "result" is the
staff member's own photo with the garment picture in a corner and a TEST band, so the whole flow (camera → upload →
job → front (and back) pictures on the page) can be checked on the live site without cost."""

import io
import time

from PIL import Image, ImageDraw, ImageOps

from apps.core import storage

from .base import InferenceError, InferenceProvider, InferenceResult

TEST_MODEL = ("test-mode", "local")


def _read(ref) -> Image.Image:
    data = storage.client().get_object(Bucket=storage.bucket_name(ref.purpose), Key=ref.key)["Body"].read()
    return ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")


class TestModeProvider(InferenceProvider):
    name = "test"
    __test__ = False  # not a pytest class

    def __init__(self, label: str = "FRONT"):
        self.label = label

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        started = time.monotonic()
        try:
            picture, cloth = _read(person), _read(garment)
        except Exception as exc:  # noqa: BLE001 - a missing or broken input is the shopper's photo problem
            raise InferenceError("INVALID_INPUT", "test mode could not read the inputs") from exc
        side = max(1, picture.width // 3)
        cloth.thumbnail((side, side))
        margin = max(8, picture.width // 40)
        frame = ImageOps.expand(cloth, border=margin // 2, fill="white")
        picture.paste(frame, (picture.width - frame.width - margin, picture.height - frame.height - margin))
        band = max(28, picture.height // 18)
        draw = ImageDraw.Draw(picture)
        draw.rectangle((0, 0, picture.width, band), fill=(200, 30, 30))
        draw.text((margin, band // 4), f"TEST MODE - no AI - {self.label}", fill="white",
                  font_size=max(12, band // 2))  # fmt: skip
        out = io.BytesIO()
        picture.save(out, "JPEG", quality=85)
        storage.client().put_object(Bucket=storage.bucket_name(output.purpose), Key=output.key, Body=out.getvalue(),
                                    ContentType="image/jpeg")  # fmt: skip
        return InferenceResult(model=TEST_MODEL[0], model_version=TEST_MODEL[1], checksum="",
                               gpu_seconds=time.monotonic() - started)  # fmt: skip

    def remove_background(self, *, source, output) -> InferenceResult:
        raise InferenceError("MODEL_ERROR", "test mode makes photo try-on pictures only")

    def image_to_3d(self, *, source, output, seed=0) -> InferenceResult:
        raise InferenceError("MODEL_ERROR", "test mode makes photo try-on pictures only")

    def health(self) -> dict:
        return {"ok": True, "models": []}
