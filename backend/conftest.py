import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache():
    """The DB rolls back per test but the cache does not; start every test from a clean cache."""
    cache.clear()
    yield
    cache.clear()
