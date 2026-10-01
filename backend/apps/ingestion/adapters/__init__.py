from .base import AdapterError, FeedAdapter, FeedResult
from .google_feed import GoogleMerchantFeedAdapter

ADAPTERS: dict[str, type[FeedAdapter]] = {adapter.key: adapter for adapter in (GoogleMerchantFeedAdapter,)}


def get_adapter(key: str) -> FeedAdapter:
    if key not in ADAPTERS:
        raise AdapterError("unknown_adapter", key)
    return ADAPTERS[key]()


__all__ = ["ADAPTERS", "AdapterError", "FeedAdapter", "FeedResult", "get_adapter"]
