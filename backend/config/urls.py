from django.urls import include, path

from apps.localization.urls import localized_patterns
from apps.website import seo
from apps.website.views import set_locale

urlpatterns = [
    path("api/v1/", include("apps.core.api.urls")),
    path("api/v1/", include("apps.localization.api.urls")),
    path("api/v1/", include("apps.accounts.api.urls")),
    path("api/v1/", include("apps.catalog.api.urls")),
    path("api/v1/", include("apps.content.api.urls")),
    path("api/v1/", include("apps.analytics.api.urls")),
    path("api/v1/", include("apps.subscriptions.api.urls")),
    path("api/v1/", include("apps.billing.api.urls")),
    path("api/v1/", include("apps.tryon.api.urls")),
    path("api/v1/", include("apps.engagement.api.urls")),
    path("control/", include("apps.control.urls")),
    path("", include("apps.affiliate.urls")),  # /r/<token>: same origin, not under /api/v1 (docs/05 §2.12)
    path("locale/", set_locale, name="set-locale"),
    path("robots.txt", seo.robots_txt, name="robots"),
    path("sitemap.xml", seo.sitemap_index, name="sitemap-index"),
    path("sitemap-<slug:language>.xml", seo.sitemap, name="sitemap"),
    path("manifest.webmanifest", seo.manifest, name="manifest"),
    # Sign-in: allauth's server-rendered views (ADR-004/024), Pixio styling in P2-T11. Unprefixed (ADR-031).
    path("accounts/", include("allauth.urls")),
    # Prometheus scrape endpoint /metrics — blocked at the CDN/WAF, scraped from the private network (docs/11 §6).
    path("", include("django_prometheus.urls")),
]
# Website pages: default language unprefixed, other enabled languages under /<code>/ (ADR-026).
urlpatterns += localized_patterns(path("", include("apps.website.urls")))

# There is no /admin/: django.contrib.admin is not installed (ADR-023).
handler403 = "apps.website.views.permission_denied"
handler404 = "apps.website.views.page_not_found"
handler429 = "apps.website.views.too_many_requests"  # used by allauth's rate limits
handler500 = "apps.website.views.server_error"
