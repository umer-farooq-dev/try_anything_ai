from django.urls import path

from .views import ConsentsView, GuestSessionView

urlpatterns = [
    path("guest/session", GuestSessionView.as_view(), name="guest-session"),
    path("me/consents", ConsentsView.as_view(), name="me-consents"),
]
