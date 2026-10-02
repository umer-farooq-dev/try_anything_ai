from django.urls import path

from . import views

urlpatterns = [
    path("plans", views.PlansView.as_view(), name="plans"),
    path("me/entitlements", views.EntitlementsView.as_view(), name="me-entitlements"),
    path("guest/entitlements", views.EntitlementsView.as_view(), name="guest-entitlements"),
    path("me/usage", views.UsageView.as_view(), name="me-usage"),
]
