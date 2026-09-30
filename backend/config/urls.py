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
urlpatterns += localized_patterns(path("", include("apps.website.urls")))

# There is no /admin/: django.contrib.admin is not installed (ADR-023).
handler403 = "apps.website.views.permission_denied"
handler404 = "apps.website.views.page_not_found"
handler500 = "apps.website.views.server_error"
