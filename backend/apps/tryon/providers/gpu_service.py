"""Client for our gpu_service (ADR-015): JSON POST signed with HMAC-SHA256 over "<timestamp>.<body>"; inputs as
signed GET URLs, outputs as signed PUT URLs, so the GPU server needs no database or storage credentials."""

import hashlib
import hmac
import json
import time
import urllib.error
import urllib.request

from apps.core import storage

from .base import InferenceError, InferenceProvider, InferenceResult, StorageRef


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return hmac.new(secret.encode(), timestamp.encode() + b"." + body, hashlib.sha256).hexdigest()


class GpuServiceProvider(InferenceProvider):
    name = "gpu_service"

    def __init__(self, *, base_url: str, secret: str, timeouts: dict[str, int]):
        if not base_url or not secret:
            raise InferenceError("PROVIDER_DOWN", "gpu service not configured")
        self.base_url, self.secret, self.timeouts = base_url.rstrip("/"), secret, timeouts

    def _call(self, path: str, payload: dict, timeout: int) -> dict:
        body = json.dumps(payload, separators=(",", ":")).encode()
        stamp = str(int(time.time()))
        request = urllib.request.Request(  # noqa: S310 - https/http URL set by staff in the console
            f"{self.base_url}{path}", data=body, method="POST" if payload else "GET",
            headers={"Content-Type": "application/json", "X-GPU-Timestamp": stamp,
                     "X-GPU-Signature": sign(self.secret, stamp, body)},
        )  # fmt: skip
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310
                return json.loads(response.read() or b"{}")
        except urllib.error.HTTPError as error:
            detail = error.read()[:300].decode(errors="replace")
            code = "INVALID_INPUT" if 400 <= error.code < 500 else "MODEL_ERROR"
            raise InferenceError("LICENCE_BLOCKED" if error.code == 451 else code, detail) from error
        except TimeoutError as error:
            raise InferenceError("TIMEOUT") from error
        except (urllib.error.URLError, ConnectionError, OSError) as error:
            raise InferenceError("PROVIDER_DOWN", str(error)[:300]) from error

    @staticmethod
    def _get(ref: StorageRef) -> str:
        return storage.signed_get(ref.purpose, ref.key)

    @staticmethod
    def _put(ref: StorageRef) -> dict:
        return {"url": storage.client(public=True).generate_presigned_url(
            "put_object", Params={"Bucket": storage.bucket_name(ref.purpose), "Key": ref.key,
                                  "ContentType": ref.content_type}, ExpiresIn=storage.SIGNED_PUT_TTL * 6,
        ), "content_type": ref.content_type}  # fmt: skip

    @staticmethod
    def _result(data: dict) -> InferenceResult:
        return InferenceResult(
            model=data.get("model", ""),
            model_version=data.get("model_version", ""),
            checksum=data.get("checksum", ""),
            gpu_seconds=float(data.get("gpu_seconds", 0)),
        )

    def remove_background(self, *, source, output) -> InferenceResult:
        payload = {"input_url": self._get(source), "output": self._put(output)}
        return self._result(self._call("/v1/bg-remove", payload, self.timeouts["bg"]))

    def image_to_3d(self, *, source, output, seed=0) -> InferenceResult:
        payload = {"input_url": self._get(source), "output": self._put(output), "seed": seed}
        return self._result(self._call("/v1/image-to-3d", payload, self.timeouts["3d"]))

    def vton(self, *, person, garment, garment_type, output) -> InferenceResult:
        payload = {"person_url": self._get(person), "garment_url": self._get(garment), "garment_type": garment_type,
                   "output": self._put(output)}  # fmt: skip
        return self._result(self._call("/v1/vton", payload, self.timeouts["vton"]))

    def health(self) -> dict:
        return self._call("/healthz", {}, 10)
