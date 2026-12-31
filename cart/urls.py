from django.urls import path

from . import api

urlpatterns = [
    path("", api.CartView.as_view(), name="cart"),
    path("items/", api.CartItemsView.as_view(), name="cart-items"),
    path("items/<int:pk>/", api.CartItemView.as_view(), name="cart-item"),
]
