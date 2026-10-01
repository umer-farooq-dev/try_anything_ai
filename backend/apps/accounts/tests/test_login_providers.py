import pytest
from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser, Permission
from django.contrib.messages.storage.fallback import FallbackStorage
from django.contrib.sessions.middleware import SessionMiddleware
from django.core.exceptions import ValidationError
from django.http import HttpResponse
from django.test import RequestFactory

from apps.accounts import services
from apps.accounts.models import LoginProviderConfig
from apps.core.models import AuditEvent
from conftest import sign_in_staff

pytestmark = pytest.mark.django_db
User = get_user_model()
PASSWORD = "x" * 12  # test-only
SECRET = "google-client-secret-value"  # noqa: S105 - fake


@pytest.fixture
def admin_user():
    user = User.objects.create_user("ops@example.com", password=PASSWORD, is_staff=True)
    user.user_permissions.add(Permission.objects.get(codename="change_loginproviderconfig"))
    return User.objects.get(pk=user.pk)


def _enable_google(actor):
    return services.save_login_provider("google", enabled=True, client_id="cid.apps", secret=SECRET, actor=actor)


def test_P2_T03_google_hidden_until_turned_on_in_console(client, admin_user):
    assert "/accounts/google/login/" not in client.get("/accounts/login/").content.decode()
    _enable_google(admin_user)
    assert "/accounts/google/login/" in client.get("/accounts/login/").content.decode()
    assert "/accounts/google/login/" in client.get("/accounts/signup/").content.decode()
    services.save_login_provider("google", enabled=False, client_id="cid.apps", secret="", actor=admin_user)
    assert "/accounts/google/login/" not in client.get("/accounts/login/").content.decode()


def test_P2_T03_secret_is_encrypted_at_rest_and_kept_when_left_blank(admin_user):
    config = _enable_google(admin_user)
    assert SECRET not in config.secret_encrypted
    services.save_login_provider("google", enabled=True, client_id="cid2.apps", secret="", actor=admin_user)
    config.refresh_from_db()
    assert (config.client_id, config.has_secret) == ("cid2.apps", True)


def test_P2_T03_cannot_turn_on_without_credentials(admin_user):
    with pytest.raises(ValidationError):
        services.save_login_provider("google", enabled=True, client_id="", secret="", actor=admin_user)
    assert not LoginProviderConfig.objects.filter(enabled=True).exists()


def test_P2_T03_changes_are_audited_without_the_secret(admin_user):
    _enable_google(admin_user)
    event = AuditEvent.objects.get(action="login_provider.updated")
    assert event.after is not None
    assert event.actor_id == admin_user.pk and SECRET not in str(event.after)
    assert event.after["enabled"] is True and event.after["credentials_changed"] is True


def test_P2_T03_console_page_saves_and_never_shows_the_secret(client, admin_user):
    sign_in_staff(client, admin_user)
    page = client.get("/control/settings/login-providers/")
    assert page.status_code == 200 and "/accounts/google/login/callback/" in page.content.decode()
    data = {"provider": "google", "enabled": "on", "client_id": "cid.apps", "secret": SECRET}
    assert client.post("/control/settings/login-providers/", data).status_code == 302
    page = client.get("/control/settings/login-providers/").content.decode()
    assert SECRET not in page and "A secret is saved" in page
    missing = client.post("/control/settings/login-providers/", {"provider": "google", "enabled": "on"})
    assert missing.status_code == 200  # client ID missing -> not saved


def test_P2_T03_console_page_requires_permission(client):
    staff = User.objects.create_user("staff@example.com", password=PASSWORD, is_staff=True)
    sign_in_staff(client, staff)
    assert client.get("/control/settings/login-providers/").status_code == 403
    assert "/control/settings/login-providers/" not in client.get("/control/").content.decode()


def test_P2_T03_google_email_matching_password_account_is_not_merged(admin_user):
    from allauth.socialaccount.adapter import get_adapter
    from allauth.socialaccount.helpers import complete_social_login

    _enable_google(admin_user)
    ada = User.objects.create_user("ada@example.com", password=PASSWORD)
    EmailAddress.objects.create(user=ada, email=ada.email, primary=True, verified=True)

    request = RequestFactory().get("/accounts/google/login/callback/")
    SessionMiddleware(lambda r: HttpResponse()).process_request(request)
    request.user = AnonymousUser()
    request._messages = FallbackStorage(request)  # type: ignore[attr-defined]
    sociallogin = SocialLogin(
        user=User(email="ada@example.com"),
        account=SocialAccount(provider="google", uid="google-sub-1"),
        email_addresses=[EmailAddress(email="ada@example.com", verified=True, primary=True)],
        provider=get_adapter().get_provider(request, "google"),
    )
    response = complete_social_login(request, sociallogin)

    assert not SocialAccount.objects.filter(user=ada).exists()  # no silent merge
    assert "_auth_user_id" not in request.session  # not signed in as ada
    assert response.status_code == 302 and response["Location"] == "/accounts/3rdparty/signup/"
