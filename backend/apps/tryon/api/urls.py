from django.urls import path

from . import views

urlpatterns = [
    path("products/<str:public_id>/tryon-config", views.TryOnConfigView.as_view(), name="tryon-config"),
    path("tryon/sessions", views.SessionsView.as_view(), name="tryon-sessions"),
    path("tryon/sessions/<str:public_id>/rendered", views.SessionRenderedView.as_view(), name="tryon-session-rendered"),
    path("tryon/sessions/<str:public_id>/end", views.SessionEndView.as_view(), name="tryon-session-end"),
    path("tryon/alignment-reports", views.AlignmentReportView.as_view(), name="tryon-alignment-reports"),
]
