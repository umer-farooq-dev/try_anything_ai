from django.urls import include, path

from apps.localization.urls import localized_patterns
from apps.website.views import set_locale

urlpatterns = [
    path("api/v1/", include("apps.core.api.urls")),
    path("api/v1/", include("apps.localization.api.urls")),
    path("control/", include("apps.control.urls")),
    path("locale/", set_locale, name="set-locale"),
    # Prometheus scrape endpoint /metrics — blocked at the CDN/WAF, scraped from the private network (docs/11 §6).
    path("", include("django_prometheus.urls")),
]
# Website pages: default language unprefixed, other enabled languages under /<code>/ (ADR-026).
# Sign-in uses allauth's server-rendered views (ADR-004/024); Pixio styling arrives in P2-T11.
urlpatterns += localized_patterns(
    path("", include("apps.website.urls")),
    path("accounts/", include("allauth.urls")),
)

# There is no /admin/: django.contrib.admin is not installed (ADR-023).
handler403 = "apps.website.views.permission_denied"
handler404 = "apps.website.views.page_not_found"
handler429 = "apps.website.views.too_many_requests"  # used by allauth's rate limits
handler500 = "apps.website.views.server_error"
