from django.urls import path

from . import views

urlpatterns = [
    path("home", views.HomeView.as_view(), name="catalog-home"),
    path("brands", views.BrandListView.as_view(), name="catalog-brands"),
    path("brands/<slug:slug>", views.BrandDetailView.as_view(), name="catalog-brand"),
    path("brands/<slug:slug>/new-arrivals", views.BrandNewArrivalsView.as_view(), name="catalog-brand-new"),
    path("categories", views.CategoryTreeView.as_view(), name="catalog-categories"),
    path("products", views.ProductListView.as_view(), name="catalog-products"),
    path("products/<slug:slug>", views.ProductDetailView.as_view(), name="catalog-product"),
    path("search/suggest", views.SuggestView.as_view(), name="catalog-suggest"),
]
