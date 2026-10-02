from django.urls import path

from . import views

urlpatterns = [
    path("pages", views.PageListView.as_view(), name="content-pages"),
    path("pages/<slug:slug>", views.PageView.as_view(), name="content-page"),
]
