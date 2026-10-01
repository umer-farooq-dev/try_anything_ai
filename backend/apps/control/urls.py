from django.urls import path

from . import content, views
from . import localization as l10n

app_name = "control"
urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    path("login/", views.ControlLoginView.as_view(), name="login"),
    path("logout/", views.ControlLogoutView.as_view(), name="logout"),
    path("status/", views.status, name="status"),
    path("activity/", views.activity, name="activity"),
    path("users/", views.users, name="users"),
    path("users/<str:public_id>/status/", views.user_status, name="user_status"),
    path("content/pages/", content.pages, name="content_pages"),
    path("content/pages/new/", content.page_edit, name="content_page_new"),
    path("content/pages/<slug:slug>/", content.page_edit, name="content_page_edit"),
    path("content/emails/", content.emails, name="content_emails"),
    path("content/emails/<str:key>/", content.email_edit, name="content_email_edit"),
    path("localization/languages/", l10n.languages, name="l10n_languages"),
    path("localization/languages/new/", l10n.language_new, name="l10n_language_new"),
    path("localization/languages/<str:code>/edit/", l10n.language_edit, name="l10n_language_edit"),
    path("localization/languages/<str:code>/toggle/", l10n.language_toggle, name="l10n_language_toggle"),
    path("localization/translations/", l10n.translations_home, name="l10n_translations_home"),
    path("localization/translations/<str:code>/", l10n.translations, name="l10n_translations"),
    path("localization/translations/<str:code>/publish-all/", l10n.translations_publish_all, name="l10n_publish_all"),
    path("localization/translations/<str:code>/export.csv", l10n.translations_export, name="l10n_export"),
    path("localization/translations/<str:code>/import/", l10n.translations_import, name="l10n_import"),
    path("localization/currencies/", l10n.currencies, name="l10n_currencies"),
    path("localization/currencies/new/", l10n.currency_new, name="l10n_currency_new"),
    path("localization/currencies/<str:code>/edit/", l10n.currency_edit, name="l10n_currency_edit"),
    path("localization/currencies/<str:code>/toggle/", l10n.currency_toggle, name="l10n_currency_toggle"),
    path("localization/rates/", l10n.rates, name="l10n_rates"),
    path("localization/countries/", l10n.countries, name="l10n_countries"),
    path("localization/defaults/", l10n.defaults, name="l10n_defaults"),
    path("settings/admins/", views.admins, name="admins"),
    path("settings/admins/new/", views.admin_new, name="admin_new"),
    path("settings/admins/<str:public_id>/edit/", views.admin_edit, name="admin_edit"),
    path("settings/admins/<str:public_id>/delete/", views.admin_delete, name="admin_delete"),
    path("settings/login-providers/", views.login_providers, name="login_providers"),
    path("settings/consent-policies/", views.consent_policies, name="consent_policies"),
    path("settings/bot-protection/", views.bot_protection, name="bot_protection"),
]
