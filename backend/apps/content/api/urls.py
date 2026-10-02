from django.urls import path

from . import views

urlpatterns = [path("pages/<slug:slug>", views.PageView.as_view(), name="content-page")]
