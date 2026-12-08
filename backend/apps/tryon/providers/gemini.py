"""Google Gemini image model ("Nano Banana") for dress photo try-on (Phase 8). Commercial use is allowed by the Gemini
API terms. The API key, model id and prompt live in the console (Photo try-on settings, ADR-031). Only `vton` is
offered; background removal and 3D stay on our gpu_service."""

import base64
import io
import json
import time
import urllib.error
import urllib.request

from PIL import Image

from apps.core import storage

from .base import InferenceError, InferenceProvider, InferenceResult, StorageRef

ENDPOINT = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _read(ref: StorageRef) -> bytes:
    return storage.client().get_object(Bucket=storage.bucket_name(ref.purpose), Key=ref.key)["Body"].read()


def _image_part(data: bytes) -> dict:
    return {"inlineData": {"mimeType": Image.open(io.BytesIO(data)).get_format_mimetype() or "image/jpeg",
                           "data": base64.b64encode(data).decode()}}  # fmt: skip


def first_image(response: dict) -> bytes:
    """The first image the model returned; a block or text-only answer is a MODEL_ERROR (never shown as a result)."""
    for candidate in response.get("candidates", []):
        for part in candidate.get("content", {}).get("parts", []):
            inline = part.get("inlineData") or part.get("inline_data")
            if inline and inline.get("data"):
                return base64.b64decode(inline["data"])
    reason = response.get("promptFeedback", {}).get("blockReason") or "no image in response"
    raise InferenceError("MODEL_ERROR", str(reason)[:300])


class GeminiProvider(InferenceProvider):
    name = "gemini"

    def __init__(self, *, api_key: str, model: str, prompt: str, timeout: int):
        if not api_key or not model:
            raise InferenceError("PROVIDER_DOWN", "gemini not configured")
        self.api_key, self.model, self.prompt, self.timeout = api_key, model, prompt, timeout

    def _call(self, body: dict) -> dict:
        request = urllib.request.Request(  # noqa: S310 - fixed https Google endpoint
            ENDPOINT.format(model=self.model), data=json.dumps(body).encode(), method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": self.api_key},
        )  # fmt: skip
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:  # noqa: S310
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            detail = error.read()[:300].decode(errors="replace")
            code = "PROVIDER_DOWN" if error.code in (429, 500, 502, 503, 504) else "INVALID_INPUT"
            raise InferenceError(code, detail) from error
        except TimeoutError as error:
            raise InferenceError("TIMEOUT") from error
        except (urllib.error.URLError, ConnectionError, OSError) as error:
            raise InferenceError("PROVIDER_DOWN", str(error)[:300]) from error

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        started = time.monotonic()
        prompt = self.prompt.replace("{garment_type}", garment_type.lower().replace("_", " "))
        body = {
            "contents": [{"parts": [{"text": prompt}, _image_part(_read(person)), _image_part(_read(garment))]}],
            "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
        }
        image = Image.open(io.BytesIO(first_image(self._call(body)))).convert("RGB")
        out = io.BytesIO()
        image.save(out, "JPEG", quality=92)
        storage.client().put_object(Bucket=storage.bucket_name(output.purpose), Key=output.key, Body=out.getvalue(),
                                    ContentType=output.content_type)  # fmt: skip
        # Version "api": the ModelRegistry entry for VTON is registered as (model id, "api") in the console.
        return InferenceResult(model=self.model, model_version="api", checksum="",
                               gpu_seconds=round(time.monotonic() - started, 2))  # fmt: skip

    def remove_background(self, *, source, output) -> InferenceResult:
        raise InferenceError("MODEL_ERROR", "gemini provider only does photo try-on")

    def image_to_3d(self, *, source, output, seed=0) -> InferenceResult:
        raise InferenceError("MODEL_ERROR", "gemini provider only does photo try-on")

    def health(self) -> dict:
        return {"ok": True, "models": [{"purpose": "VTON", "name": self.model, "version": "api", "checksum": ""}]}
