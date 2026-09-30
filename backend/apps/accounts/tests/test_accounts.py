import pytest
from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.db import IntegrityError
from django.test import override_settings

from apps.accounts.enums import UserStatus
from apps.core.models import PUBLIC_ID_RE

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only


def test_P2_T01_user_has_docs04_defaults():
    user = User.objects.create_user("Ada@Example.com", password=PASSWORD)
    assert PUBLIC_ID_RE.match(user.public_id) and user.public_id.startswith("usr_")
    assert (user.email, user.status, user.timezone) == ("Ada@example.com", UserStatus.ACTIVE, "UTC")
    assert (user.locale, user.display_currency, user.country) == ("", "", "")
    assert user.email_verified_at is None and user.deleted_at is None and not user.is_staff


def test_P2_T01_email_is_unique_case_insensitively():
    User.objects.create_user("ada@example.com", password=PASSWORD)
    with pytest.raises(IntegrityError):
        User.objects.create_user("ADA@example.com", password=PASSWORD)


def test_P2_T01_login_by_email_ignores_case():
    user = User.objects.create_user("ada@example.com", password=PASSWORD)
    assert authenticate(username="ADA@Example.COM", password=PASSWORD) == user
    assert authenticate(username="ada@example.com", password="wrong") is None


def test_P2_T01_passwords_are_hashed_with_argon2():
    from config.settings import base  # test settings swap in MD5 for speed

    with override_settings(PASSWORD_HASHERS=base.PASSWORD_HASHERS):
        user = User.objects.create_user("ada@example.com", password=PASSWORD)
    assert user.password.startswith("argon2")


def test_P2_T01_session_cookie_name_matches_api_spec():
    assert settings.SESSION_COOKIE_NAME == "ta_session"


def test_P2_T01_superuser_is_staff():
    admin = User.objects.create_superuser("root@example.com", password=PASSWORD)
    assert admin.is_staff and admin.is_superuser
