from django.urls import path

from . import views

urlpatterns = [path("products/<str:public_id>/tryon-config", views.TryOnConfigView.as_view(), name="tryon-config")]
