from django.urls import path

from src.configuration.views import BootstrapView

from .views import LivenessView, MetaView, ReadinessView

app_name = "api"

urlpatterns = [
    path("meta/", MetaView.as_view(), name="meta"),
    path("bootstrap/", BootstrapView.as_view(), name="bootstrap"),
    path("health/live/", LivenessView.as_view(), name="health-live"),
    path("health/ready/", ReadinessView.as_view(), name="health-ready"),
]
