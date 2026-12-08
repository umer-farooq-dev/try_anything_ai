from django.urls import path

from . import views

urlpatterns = [
    path("site/config", views.SiteConfigView.as_view(), name="site-config"),
    path("site/navigation", views.NavigationView.as_view(), name="site-navigation"),
    path("site/pages/<slug:slug>/layout", views.PageLayoutView.as_view(), name="site-page-layout"),
    path("pages", views.PageListView.as_view(), name="content-pages"),
    path("pages/<slug:slug>", views.PageView.as_view(), name="content-page"),
]
