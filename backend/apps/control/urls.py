from django.urls import path

from . import views

app_name = "control"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.ControlLoginView.as_view(), name="login"),
    path("logout/", views.ControlLogoutView.as_view(), name="logout"),
    path("status/", views.status, name="status"),
    path("activity/", views.activity, name="activity"),
    path("users/", views.users, name="users"),
    path("users/<str:public_id>/status/", views.user_status, name="user_status"),
    path("settings/login-providers/", views.login_providers, name="login_providers"),
    path("settings/consent-policies/", views.consent_policies, name="consent_policies"),
    path("settings/bot-protection/", views.bot_protection, name="bot_protection"),
]
