from django.urls import path

from src.website.control import legacy_dashboard

app_name = 'dashboard'
urlpatterns = [

    path('', legacy_dashboard, name='dashboard'),

]
