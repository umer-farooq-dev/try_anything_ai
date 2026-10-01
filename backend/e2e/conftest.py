import os

import pytest

# Playwright's sync API runs an event loop in the test thread; Django's ORM calls from the test are still sync.
os.environ.setdefault("DJANGO_ALLOW_ASYNC_UNSAFE", "true")


@pytest.fixture
def csp_violations(page):
    """Every Content-Security-Policy violation or JS error the page reports (docs/09 §4)."""
    found: list[str] = []
    page.on("console", lambda msg: found.append(msg.text) if "Content Security Policy" in msg.text else None)
    page.on("pageerror", lambda error: found.append(str(error)))
    return found
