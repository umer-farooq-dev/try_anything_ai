from django.urls import path

from . import views

urlpatterns = [
    path("favorites", views.FavoritesView.as_view(), name="favorites"),
    path("favorites/<str:product_id>", views.FavoriteView.as_view(), name="favorite"),
    path("looks", views.LooksView.as_view(), name="looks"),
    path("looks/<str:look_id>", views.LookView.as_view(), name="look"),
    path("me/style-profile", views.StyleProfileView.as_view(), name="style-profile"),
    path("me/style-profile/reset", views.StyleProfileResetView.as_view(), name="style-profile-reset"),
    path("recommendations", views.RecommendationsView.as_view(), name="recommendations"),
]
