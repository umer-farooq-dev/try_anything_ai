from django.urls import path

from . import views

urlpatterns = [path("events/batch", views.EventBatchView.as_view(), name="events-batch")]
