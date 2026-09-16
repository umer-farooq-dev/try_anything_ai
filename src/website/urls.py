from django.urls import path

from .control import dashboard
from .views import HomeView

app_name = "website"
urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('control/', dashboard, name='control'),
    path('control/languages/', dashboard, {'section': 'languages'}, name='control-languages'),
    path('control/currencies/', dashboard, {'section': 'currencies'}, name='control-currencies'),
    path('control/status/', dashboard, {'section': 'status'}, name='control-status'),
    path('control/activity/', dashboard, {'section': 'activity'}, name='control-activity'),
]
