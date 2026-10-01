from django.urls import path

from . import account
from .views import HomeView, content_page

app_name = "website"
urlpatterns = [
    path("", HomeView.as_view(), name="home"),
    path("account/security/", account.security, name="account_security"),
    path("account/sessions/<int:session_id>/revoke/", account.revoke_session, name="account_revoke_session"),
    path("account/sessions/revoke-others/", account.revoke_other_sessions, name="account_revoke_others"),
    path("account/privacy/", account.privacy, name="account_privacy"),
    path("pages/<slug:slug>/", content_page, name="page"),
]
