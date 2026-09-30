from django.urls import include, path

urlpatterns = [
    path("api/v1/", include("apps.core.api.urls")),
    path("api/v1/", include("apps.localization.api.urls")),
    # Prometheus scrape endpoint /metrics — blocked at the CDN/WAF, scraped from the private network (docs/11 §6).
    path("", include("django_prometheus.urls")),
]
