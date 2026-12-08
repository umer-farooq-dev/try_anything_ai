from django.urls import path

from . import account, billing, catalog, engagement, partners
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
    path("p/<slug:slug>/try/", catalog.try_on, name="try_on"),
    path("p/<slug:slug>/photo/", catalog.photo_try_on, name="photo_try_on"),
    path("p/<slug:slug>/dress/", catalog.live_dress, name="live_dress"),
    path("redirect-error/", catalog.redirect_error, name="redirect_error"),
    path("pricing/", billing.pricing, name="pricing"),
    path("pricing/choose/", billing.choose_plan, name="choose_plan"),
    path("billing/gateway/<slug:provider>/logo.png", billing.gateway_logo, name="gateway_logo"),
    path("account/", billing.dashboard, name="account_dashboard"),
    path("account/billing/", billing.account_billing, name="account_billing"),
    path("account/billing/return/", billing.billing_return, name="account_billing_return"),
    path("account/billing/cancel/", billing.cancel, name="account_billing_cancel"),
    path("account/billing/resume/", billing.resume, name="account_billing_resume"),
    path("account/billing/change/", billing.change_plan, name="account_billing_change"),
    path("account/billing/portal/", billing.portal, name="account_billing_portal"),
    path("account/security/", account.security, name="account_security"),
    path("account/sessions/<int:session_id>/revoke/", account.revoke_session, name="account_revoke_session"),
    path("account/sessions/revoke-others/", account.revoke_other_sessions, name="account_revoke_others"),
    path("account/privacy/", account.privacy, name="account_privacy"),
    path("account/style/", engagement.style_profile, name="account_style"),
    path("account/style/reset/", engagement.reset_style_profile, name="account_style_reset"),
    path("saved/", engagement.saved, name="saved"),
    path("demo/<str:token>/", partners.demo, name="partner_demo"),
    path("pages/<slug:slug>/", content_page, name="page"),
    path("bot/", content_page, {"slug": "bot"}, name="bot"),  # crawler info + removal contact (docs/09)
]
