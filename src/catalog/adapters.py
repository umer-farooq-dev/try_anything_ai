from collections.abc import Iterable
from typing import Protocol


class SourceAdapter(Protocol):
    """Approved source integrations implement this normalized, cursor-aware boundary."""

    def fetch(self, *, cursor: str = "", etag: str = "") -> Iterable[dict]: ...


class ManualJSONAdapter:
    """Validates the normalized JSON feed format used by controlled admin uploads."""

    @staticmethod
    def parse(payload: object) -> list[dict]:
        if not isinstance(payload, list) or not all(isinstance(record, dict) for record in payload):
            raise ValueError("The file must contain a JSON array of normalized catalog records.")
        return payload
