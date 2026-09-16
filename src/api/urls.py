from django.urls import path

from src.configuration.views import BootstrapView

from .views import AccountDataExportView, AccountDeletionView, ConsentView, LivenessView, MetaView, ReadinessView

app_name = "api"

urlpatterns = [
    path("meta/", MetaView.as_view(), name="meta"),
    path("bootstrap/", BootstrapView.as_view(), name="bootstrap"),
    path("health/live/", LivenessView.as_view(), name="health-live"),
    path("health/ready/", ReadinessView.as_view(), name="health-ready"),
    path("account/consents/", ConsentView.as_view(), name="account-consents"),
    path("account/export/", AccountDataExportView.as_view(), name="account-export"),
    path("account/deletion/", AccountDeletionView.as_view(), name="account-deletion"),
]
