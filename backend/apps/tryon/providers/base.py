"""ADR-015: the only way Django code asks for AI work. Implementations: our own gpu_service (self-hosted, OQ-4)
and a fake for tests/local. Inputs and outputs are storage objects; the GPU side never touches the database."""

from abc import ABC, abstractmethod
from dataclasses import dataclass


class InferenceError(Exception):
    """`code`: TIMEOUT | PROVIDER_DOWN | MODEL_ERROR | INVALID_INPUT | LICENCE_BLOCKED."""

    def __init__(self, code: str, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}" if detail else code)


@dataclass(frozen=True)
class StorageRef:
    purpose: str  # core.storage bucket purpose
    key: str
    content_type: str = ""


@dataclass(frozen=True)
class InferenceResult:
    model: str
    model_version: str
    checksum: str
    gpu_seconds: float


class InferenceProvider(ABC):
    name: str

    @abstractmethod
    def remove_background(self, *, source: StorageRef, output: StorageRef) -> InferenceResult: ...

    @abstractmethod
    def image_to_3d(self, *, source: StorageRef, output: StorageRef, seed: int = 0) -> InferenceResult: ...

    @abstractmethod
    def vton(
        self, *, person: StorageRef, garment: StorageRef, garment_type: str, output: StorageRef
    ) -> InferenceResult:
        """Phase 8 (dress photo try-on)."""

    @abstractmethod
    def health(self) -> dict:
        """{"ok": bool, "models": [{purpose, name, version, checksum}], ...}"""
