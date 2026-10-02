from django.urls import path

from . import account, catalog
from .views import content_page

app_name = "website"
urlpatterns = [
    path("", catalog.home, name="home"),
    path("brands/", catalog.brands, name="brands"),
    path("brands/<slug:brand_slug>/", catalog.brand, name="brand"),
    path("brands/<slug:brand_slug>/<path:category_path>/", catalog.brand_category, name="brand_category"),
    path("c/<path:category_path>/", catalog.category, name="category"),
    path("search/", catalog.search, name="search"),
    path("p/<slug:slug>/", catalog.product, name="product"),
    path("redirect-error/", catalog.redirect_error, name="redirect_error"),
    path("account/security/", account.security, name="account_security"),
    path("account/sessions/<int:session_id>/revoke/", account.revoke_session, name="account_revoke_session"),
    path("account/sessions/revoke-others/", account.revoke_other_sessions, name="account_revoke_others"),
    path("account/privacy/", account.privacy, name="account_privacy"),
    path("pages/<slug:slug>/", content_page, name="page"),
    path("bot/", content_page, {"slug": "bot"}, name="bot"),  # crawler info + removal contact (docs/09)
]
