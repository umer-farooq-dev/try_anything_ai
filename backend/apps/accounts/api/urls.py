from django.urls import path

from .views import GuestSessionView

urlpatterns = [path("guest/session", GuestSessionView.as_view(), name="guest-session")]
