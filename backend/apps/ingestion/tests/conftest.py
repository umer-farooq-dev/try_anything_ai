import pytest

from apps.ingestion.tests.factories import make_feed_source


@pytest.fixture
def source():
    return make_feed_source()
