"""Feed / API adapters (P3-T05). `MerchantSource.adapter` names one of `ADAPTERS`; the ingestion run (P3-T06)
calls `fetch(source)` and stores/normalizes what comes back exactly like spider output.

Fetching is polite and honest like the crawler (same user agent, conditional GET by ETag/Last-Modified), and the
feed key, if any, is the console-entered secret (ADR-031) substituted for `{secret}` in the source address.
"""

import gzip
import os
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

import requests

from apps.core import crypto
from apps.core.exceptions import RetryableError
from scrapers.middlewares import bucket

from ..models import MerchantSource
from ..schemas import RawProductItem

MAX_FEED_BYTES = 300 * 1024 * 1024  # ponytail: whole feed in memory; stream-parse if feeds outgrow this
USER_AGENT = "TryAnythingBot/1.0 (+{site}/pages/bot/)"


class AdapterError(Exception):
    """Not retryable; `code` goes to ImportRun.error_summary: auth_failed, not_found, too_large, unreadable,
    missing_secret, unknown_adapter."""

    def __init__(self, code: str, detail: str = ""):
        self.code, self.detail = code, detail
        super().__init__(f"{code}: {detail}")


@dataclass
class FeedResult:
    items: list[RawProductItem] = field(default_factory=list)
    invalid: list[tuple[str, str]] = field(default_factory=list)  # (row reference, problem) → SCHEMA_INVALID
    cursor: dict = field(default_factory=dict)  # next MerchantSource.last_cursor
    http_status: int = 0
    not_modified: bool = False  # 304: nothing changed since the last run
    http_stats: dict = field(default_factory=dict)  # bucket → count, as ImportRun.http_stats


def feed_url(source: MerchantSource) -> str:
    if "{secret}" not in source.base_url:
        return source.base_url
    if not source.credentials_encrypted:
        raise AdapterError("missing_secret")
    return source.base_url.replace("{secret}", crypto.decrypt(source.credentials_encrypted))


def download(source: MerchantSource) -> tuple[bytes | None, int, dict]:
    """GET the feed. → (body or None when 304, status, cursor). Raises RetryableError / AdapterError."""
    site = os.environ.get("PUBLIC_SITE_URL", "https://tryanything.example").rstrip("/")
    headers = {"User-Agent": USER_AGENT.format(site=site), "Accept-Encoding": "gzip"}
    cursor = source.last_cursor or {}
    if cursor.get("etag"):
        headers["If-None-Match"] = cursor["etag"]
    if cursor.get("last_modified"):
        headers["If-Modified-Since"] = cursor["last_modified"]
    try:
        response = requests.get(feed_url(source), headers=headers, timeout=(10, 120), stream=True)
    except requests.RequestException as exc:
        raise RetryableError("feed unreachable") from exc
    with response:
        status = response.status_code
        if status == 304:
            return None, status, cursor
        if status in (401, 403):
            raise AdapterError("auth_failed", str(status))
        if status == 404:
            raise AdapterError("not_found")
        if status == 429 or status >= 500:
            raise RetryableError(f"feed answered {status}")
        if status >= 400:
            raise AdapterError("unreadable", str(status))
        body = bytearray()
        for chunk in response.iter_content(chunk_size=1 << 16):
            body += chunk
            if len(body) > MAX_FEED_BYTES:
                raise AdapterError("too_large")
        next_cursor = {key: value for key, value in (
            ("etag", response.headers.get("ETag", "")), ("last_modified", response.headers.get("Last-Modified", "")),
        ) if value}  # fmt: skip
    data = bytes(body)
    if data[:2] == b"\x1f\x8b":  # a .gz file (not transport compression, which requests already undid)
        data = gzip.decompress(data)
    return data, status, next_cursor


class FeedAdapter(ABC):
    key: str

    def fetch(self, source: MerchantSource) -> FeedResult:
        body, status, cursor = download(source)
        stats = {name: 1} if (name := bucket(status)) else {}
        if body is None:
            return FeedResult(cursor=cursor, http_status=status, not_modified=True, http_stats=stats)
        result = self.parse(body, source=source)
        result.cursor, result.http_status, result.http_stats = cursor, status, stats
        return result

    @abstractmethod
    def parse(self, body: bytes, *, source: MerchantSource) -> FeedResult: ...
