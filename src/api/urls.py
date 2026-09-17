from allauth.headless.constants import Client
from allauth.headless.urls import build_urlpatterns
from django.urls import include, path

from src.configuration.views import BootstrapView

from .views import (
    AccountDataExportView,
    AccountDeletionView,
    AccountPreferencesView,
    BrandListView,
    CategoryListView,
    ConsentView,
    LivenessView,
    MetaView,
    ProductDetailView,
    ProductListView,
    ReadinessView,
    TryOnConfigView,
)

app_name = "api"
identity_patterns = build_urlpatterns(Client.BROWSER)[0].url_patterns
mobile_identity_patterns = build_urlpatterns(Client.APP)[0].url_patterns

urlpatterns = [
    path("", include((identity_patterns, "identity"), namespace="identity")),
    path("mobile/", include((mobile_identity_patterns, "mobile-identity"), namespace="mobile-identity")),
    path("meta/", MetaView.as_view(), name="meta"),
    path("bootstrap/", BootstrapView.as_view(), name="bootstrap"),
    path("health/live/", LivenessView.as_view(), name="health-live"),
    path("health/ready/", ReadinessView.as_view(), name="health-ready"),
    path("account/consents/", ConsentView.as_view(), name="account-consents"),
    path("account/export/", AccountDataExportView.as_view(), name="account-export"),
    path("account/deletion/", AccountDeletionView.as_view(), name="account-deletion"),
    path("account/preferences/", AccountPreferencesView.as_view(), name="account-preferences"),
    path("catalog/brands/", BrandListView.as_view(), name="catalog-brands"),
    path("catalog/categories/", CategoryListView.as_view(), name="catalog-categories"),
    path("catalog/products/", ProductListView.as_view(), name="catalog-products"),
    path("catalog/products/<slug:slug>/", ProductDetailView.as_view(), name="catalog-product-detail"),
    path("catalog/products/<slug:slug>/try-on-config/", TryOnConfigView.as_view(), name="catalog-try-on-config"),
]
