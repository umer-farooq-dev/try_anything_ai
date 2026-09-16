from django.urls import path

from .control import dashboard
from .views import HomeView

app_name = "website"
urlpatterns = [
    path('', HomeView.as_view(), name='home'),
    path('control/', dashboard, name='control'),
    path('control/preview/<slug:template_name>/', dashboard, name='control-page'),
]
