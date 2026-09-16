from django.urls import path

from .control import configuration_defaults, configuration_editor, dashboard
from .views import HomeView

app_name = "website"
urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('control/', dashboard, name='control'),
    path('control/languages/', dashboard, {'section': 'languages'}, name='control-languages'),
    path('control/currencies/', dashboard, {'section': 'currencies'}, name='control-currencies'),
    path('control/translations/', dashboard, {'section': 'translations'}, name='control-translations'),
    path('control/rates/', dashboard, {'section': 'rates'}, name='control-rates'),
    path('control/defaults/', configuration_defaults, name='control-defaults'),
    path('control/edit/<str:kind>/new/', configuration_editor, name='control-editor-new'),
    path('control/edit/<str:kind>/<int:pk>/', configuration_editor, name='control-editor'),
    path('control/status/', dashboard, {'section': 'status'}, name='control-status'),
    path('control/activity/', dashboard, {'section': 'activity'}, name='control-activity'),
]
