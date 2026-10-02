"""Model runners. Each reports {purpose, name, version, checksum}; Django refuses results from any model that is not
registered with a commercial-use licence (console → AI model licences). Heavy libraries load lazily, once."""

import hashlib
import io
import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path

from PIL import Image


class RunnerUnavailable(Exception):
    """The model's libraries or weights are not installed on this server."""


@dataclass
class Output:
    data: bytes
    content_type: str
    gpu_seconds: float


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


class BackgroundRemover:
    """rembg (MIT) with the u2net family; CPU works, GPU is faster."""

    purpose = "BG_REMOVAL"

    def __init__(self):
        self.model = os.environ.get("GPU_BG_MODEL", "u2net")
        self._session = None
        self._lock = threading.Lock()

    def info(self) -> dict:
        weights = Path(os.environ.get("U2NET_HOME", Path.home() / ".u2net")) / f"{self.model}.onnx"
        checksum = _sha256_file(weights) if weights.exists() else ""
        return {"purpose": self.purpose, "name": f"rembg-{self.model}", "version": _version("rembg"),
                "checksum": checksum}  # fmt: skip

    def run(self, image: bytes, **_) -> Output:
        try:
            from rembg import new_session, remove
        except ImportError as error:
            raise RunnerUnavailable("rembg is not installed") from error
        with self._lock:
            if self._session is None:
                self._session = new_session(self.model)
        start = time.monotonic()
        cutout = remove(image, session=self._session)
        return Output(cutout, "image/png", time.monotonic() - start)


class TrellisImageTo3D:
    """Microsoft TRELLIS (image → textured mesh → GLB). Needs an NVIDIA GPU; installed by scripts/install_trellis.sh."""

    purpose = "IMAGE_TO_3D"

    def __init__(self):
        self.model_id = os.environ.get("GPU_3D_MODEL", "microsoft/TRELLIS-image-large")
        self.revision = os.environ.get("GPU_3D_REVISION", "")
        self._pipeline = None
        self._lock = threading.Lock()

    def info(self) -> dict:
        return {"purpose": self.purpose, "name": self.model_id.split("/")[-1].lower(),
                "version": self.revision or "unpinned", "checksum": self.revision}  # fmt: skip

    def run(self, image: bytes, seed: int = 0, **_) -> Output:
        try:
            from trellis.pipelines import TrellisImageTo3DPipeline
            from trellis.utils import postprocessing_utils
        except ImportError as error:
            raise RunnerUnavailable("TRELLIS is not installed") from error
        with self._lock:
            if self._pipeline is None:
                self._pipeline = TrellisImageTo3DPipeline.from_pretrained(self.model_id)
                self._pipeline.cuda()
            start = time.monotonic()
            outputs = self._pipeline.run(Image.open(io.BytesIO(image)), seed=seed)
            mesh = postprocessing_utils.to_glb(outputs["gaussian"][0], outputs["mesh"][0], simplify=0.95,
                                               texture_size=int(os.environ.get("GPU_3D_TEXTURE", "1024")))  # fmt: skip
            buffer = io.BytesIO()
            mesh.export(buffer, file_type="glb")
        return Output(buffer.getvalue(), "model/gltf-binary", time.monotonic() - start)


class VtonRunner:
    """Dress photo try-on (Phase 8): the open-source model is chosen and registered then."""

    purpose = "VTON"

    def info(self) -> dict:
        return {"purpose": self.purpose, "name": "none", "version": "0", "checksum": ""}

    def run(self, image: bytes, **_) -> Output:
        raise RunnerUnavailable("no try-on model installed yet (Phase 8)")


class FakeRunner:
    """GPU_FAKE=1 (tests, smoke checks): echoes the input, no ML libraries needed."""

    def __init__(self, purpose: str):
        self.purpose = purpose

    def info(self) -> dict:
        return {"purpose": self.purpose, "name": f"fake-{self.purpose.lower()}", "version": "1", "checksum": "fake"}

    def run(self, image: bytes, **_) -> Output:
        return Output(image, "application/octet-stream", 0.01)


def _version(package: str) -> str:
    try:
        from importlib.metadata import version

        return version(package)
    except Exception:  # noqa: BLE001 - not installed
        return "not-installed"


def build() -> dict:
    if os.environ.get("GPU_FAKE") == "1":
        return {purpose: FakeRunner(purpose) for purpose in ("BG_REMOVAL", "IMAGE_TO_3D", "VTON")}
    return {"BG_REMOVAL": BackgroundRemover(), "IMAGE_TO_3D": TrellisImageTo3D(), "VTON": VtonRunner()}
