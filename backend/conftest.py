import time

import pytest
from django.core.cache import cache


@pytest.fixture(autouse=True)
def _clear_cache():
    """The DB rolls back per test but the cache does not; start every test from a clean cache."""
    cache.clear()
    yield
    cache.clear()


def sign_in_staff(client, user):
    """Signs a staff user in the way the console requires (ADR-004): TOTP enrolled + an MFA-verified session."""
    from allauth.mfa.totp.internal.auth import TOTP, generate_totp_secret

    TOTP.activate(user, generate_totp_secret())
    client.force_login(user)
    session = client.session
    now = time.time()
    session["account_authentication_methods"] = [
        {"method": "password", "at": now, "email": user.email},
        {"method": "mfa", "at": now, "type": "totp"},
    ]
    session.save()
    return client


@pytest.fixture
def staff_login():
    return sign_in_staff
