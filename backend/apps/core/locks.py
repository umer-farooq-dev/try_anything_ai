import secrets
from contextlib import contextmanager

from django.core.cache import cache


@contextmanager
def lock(key: str, ttl: int = 300):
    """Distributed lock on the Redis cache (ADR-007). Yields True if acquired, False if someone else holds it."""
    cache_key = f"lock:{key}"
    token = secrets.token_hex(8)
    acquired = cache.add(cache_key, token, ttl)
    try:
        yield acquired
    finally:
        # ponytail: get-then-delete is not atomic; a holder whose TTL expired mid-task could free a newer lock.
        # Switch to a Redis compare-and-delete script if lock contention becomes real.
        if acquired and cache.get(cache_key) == token:
            cache.delete(cache_key)
