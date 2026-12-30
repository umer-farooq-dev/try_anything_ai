"""Hosted photo try-on APIs (ADR-039), each behind the same InferenceProvider contract as Gemini and our gpu_service:
OpenAI GPT Image (edits with two reference pictures), Black Forest Labs FLUX VTO and FASHN. Keys, model ids, prompts
and options come from the console (System settings → AI providers). Only `vton` is offered."""

import time
from urllib.parse import urlsplit

from . import http
from .base import InferenceError, InferenceProvider, InferenceResult


class _Hosted(InferenceProvider):
    name = "hosted"

    def __init__(self, *, api_key: str, model: str, prompt: str, timeout: int, options: dict):
        if not api_key or not model:
            raise InferenceError("PROVIDER_DOWN", f"{self.name} not configured")
        self.api_key, self.model, self.prompt, self.timeout, self.options = api_key, model, prompt, timeout, options

    def _prompt(self, garment_type: str) -> str:
        return self.prompt.replace("{garment_type}", garment_type.lower().replace("_", " "))

    def _done(self, started: float) -> InferenceResult:
        # Version "api": register (model id, "api") in AI model licences, like Gemini.
        return InferenceResult(model=self.model, model_version="api", checksum="",
                               gpu_seconds=round(time.monotonic() - started, 2))  # fmt: skip

    def _poll(self, fetch, started: float, interval: float = 1.0) -> dict:
        while time.monotonic() - started < self.timeout:
            answer = fetch()
            if answer is not None:
                return answer
            time.sleep(interval)
        raise InferenceError("TIMEOUT")

    def remove_background(self, *, source, output) -> InferenceResult:
        raise InferenceError("MODEL_ERROR", f"{self.name} only does photo try-on")

    def image_to_3d(self, *, source, output, seed=0) -> InferenceResult:
        raise InferenceError("MODEL_ERROR", f"{self.name} only does photo try-on")

    def health(self) -> dict:
        return {"ok": True, "models": [{"purpose": "VTON", "name": self.model, "version": "api", "checksum": ""}]}


class OpenAIImageProvider(_Hosted):
    """POST /v1/images/edits (JSON) with the person and the garment as two images; answer data[0].b64_json."""

    name = "openai"

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        started = time.monotonic()
        body = {
            "model": self.model,
            "prompt": self._prompt(garment_type),
            "images": [
                {"image_url": http.data_url(http.read(person))},
                {"image_url": http.data_url(http.read(garment))},
            ],
            "n": 1,
            "size": self.options.get("size", "auto"),
            "quality": self.options.get("quality", "medium"),
            "output_format": "jpeg",
        }
        answer = http.request_json("https://api.openai.com/v1/images/edits", body=body, timeout=self.timeout,
                                   headers={"Authorization": f"Bearer {self.api_key}"})  # fmt: skip
        images = [item.get("b64_json") for item in answer.get("data", []) if item.get("b64_json")]
        if not images:
            raise InferenceError("MODEL_ERROR", "no image in response")
        http.save_jpeg(output, http.decode_data(images[0]))
        return self._done(started)


class FluxVtoProvider(_Hosted):
    """POST {host}/v1/flux-tools/{model} → polling_url → status "Ready" → result.sample (signed, 10 minutes)."""

    name = "flux_vto"
    FAILED = {"Error", "Failed", "Request Moderated", "Content Moderated", "Task not found", "No Card Generated"}

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        started = time.monotonic()
        host = self.options.get("host", "https://api.bfl.ai").rstrip("/")
        headers = {"x-key": self.api_key}
        body = {
            "prompt": self._prompt(garment_type),
            "person": http.data_url(http.read(person)),
            "garment": http.data_url(http.read(garment)),
            "output_format": "jpeg",
            "safety_tolerance": int(self.options.get("safety_tolerance", 2)),
        }
        task = http.request_json(f"{host}/v1/flux-tools/{self.model}", body=body, headers=headers, timeout=60)
        polling = task.get("polling_url") or f"{host}/v1/get_result?id={task.get('id', '')}"
        polling_host = urlsplit(polling).hostname or ""
        if not polling.startswith("https://") or not (polling_host == "bfl.ai" or polling_host.endswith(".bfl.ai")):
            raise InferenceError("MODEL_ERROR", "unexpected polling url")

        def fetch():
            answer = http.request_json(polling, headers=headers, timeout=30)
            status = answer.get("status", "")
            if status == "Ready":
                return answer
            if status in self.FAILED:
                raise InferenceError("MODEL_ERROR", f"flux vto: {status}")
            return None

        result = self._poll(fetch, started)
        sample = (result.get("result") or {}).get("sample", "")
        http.save_jpeg(output, http.download(sample, hosts=("bfl.ai", "bfl.ml"), timeout=60))
        return self._done(started)


class FashnProvider(_Hosted):
    """POST /v1/run {model_name, inputs{model_image, product_image}} → GET /v1/status/{id} → output[0]."""

    name = "fashn"
    BASE = "https://api.fashn.ai/v1"

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        started = time.monotonic()
        headers = {"Authorization": f"Bearer {self.api_key}"}
        inputs = {
            "model_image": http.data_url(http.read(person)),
            "product_image": http.data_url(http.read(garment)),
            "generation_mode": self.options.get("generation_mode", "balanced"),
            "resolution": self.options.get("resolution", "1k"),
            "num_images": 1,
            "output_format": "jpeg",
            "return_base64": True,
        }
        if prompt := self._prompt(garment_type).strip():
            inputs["prompt"] = prompt
        task = http.request_json(f"{self.BASE}/run", body={"model_name": self.model, "inputs": inputs},
                                 headers=headers, timeout=60)  # fmt: skip
        if task.get("error") or not task.get("id"):
            raise InferenceError("INVALID_INPUT", str(task.get("error") or "no prediction id")[:300])

        def fetch():
            answer = http.request_json(f"{self.BASE}/status/{task['id']}", headers=headers, timeout=30)
            status = answer.get("status", "")
            if status == "completed":
                return answer
            if status == "failed":
                raise InferenceError("MODEL_ERROR", str(answer.get("error") or "failed")[:300])
            return None

        result = self._poll(fetch, started, interval=2.0)
        first = (result.get("output") or [""])[0]
        picture = (http.decode_data(first) if first.startswith("data:")
                   else http.download(first, hosts=("fashn.ai",), timeout=60))  # fmt: skip
        http.save_jpeg(output, picture)
        return self._done(started)
