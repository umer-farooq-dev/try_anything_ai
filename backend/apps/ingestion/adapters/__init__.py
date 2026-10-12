from .base import AdapterError, FeedAdapter, FeedResult
from .google_feed import GoogleMerchantFeedAdapter

ADAPTERS: dict[str, type[FeedAdapter]] = {adapter.key: adapter for adapter in (GoogleMerchantFeedAdapter,)}


def registry() -> list[dict[str, object]]:
    """Stable connector metadata for the control console and future mobile/system APIs."""
    return [
        {
            "key": key,
            "kind": "FEED",
            "version": getattr(adapter, "version", "1"),
            "healthy": True,
        }
        for key, adapter in sorted(ADAPTERS.items())
    ]


def get_adapter(key: str) -> FeedAdapter:
    if key not in ADAPTERS:
        raise AdapterError("unknown_adapter", key)
    return ADAPTERS[key]()


__all__ = ["ADAPTERS", "AdapterError", "FeedAdapter", "FeedResult", "get_adapter", "registry"]
