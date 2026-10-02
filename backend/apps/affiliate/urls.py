from django.urls import path

from . import views

app_name = "affiliate"
urlpatterns = [path("r/<str:token>", views.follow, name="redirect")]
