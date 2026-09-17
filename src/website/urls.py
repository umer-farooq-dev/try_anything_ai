from django.urls import path

from .control import (
    change_user_status,
    configuration_defaults,
    configuration_editor,
    dashboard,
    export_translations,
    import_catalog_source,
    import_translations,
    merchant_source_editor,
    revoke_user_session,
)
from .views import HomeView

app_name = "website"
urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('control/', dashboard, name='control'),
    path('control/languages/', dashboard, {'section': 'languages'}, name='control-languages'),
    path('control/currencies/', dashboard, {'section': 'currencies'}, name='control-currencies'),
    path('control/translations/', dashboard, {'section': 'translations'}, name='control-translations'),
    path('control/translations/export.csv', export_translations, name='control-translations-export'),
    path('control/translations/import/', import_translations, name='control-translations-import'),
    path('control/rates/', dashboard, {'section': 'rates'}, name='control-rates'),
    path('control/users/', dashboard, {'section': 'users'}, name='control-users'),
    path('control/sources/', dashboard, {'section': 'sources'}, name='control-sources'),
    path('control/sources/new/', merchant_source_editor, name='control-source-new'),
    path('control/sources/<int:pk>/', merchant_source_editor, name='control-source-edit'),
    path('control/sources/<int:pk>/import/', import_catalog_source, name='control-source-import'),
    path('control/catalog/', dashboard, {'section': 'catalog'}, name='control-catalog'),
    path('control/assets/', dashboard, {'section': 'assets'}, name='control-assets'),
    path('control/users/<int:pk>/status/', change_user_status, name='control-user-status'),
    path('control/sessions/<int:pk>/revoke/', revoke_user_session, name='control-session-revoke'),
    path('control/defaults/', configuration_defaults, name='control-defaults'),
    path('control/edit/<str:kind>/new/', configuration_editor, name='control-editor-new'),
    path('control/edit/<str:kind>/<int:pk>/', configuration_editor, name='control-editor'),
    path('control/status/', dashboard, {'section': 'status'}, name='control-status'),
    path('control/activity/', dashboard, {'section': 'activity'}, name='control-activity'),
]
