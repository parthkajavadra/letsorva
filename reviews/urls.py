from django.urls import path

from . import api

urlpatterns = [
    path("products/<slug:slug>/reviews/", api.ProductReviewsView.as_view(), name="product-reviews"),
    path("reviews/<int:pk>/", api.ReviewView.as_view(), name="review"),
]
