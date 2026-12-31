from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.response import Response
from rest_framework.views import APIView

from accounts.models import User
from letsorva.exceptions import Conflict
from orders.services import shipping_for

from .models import CartItem
from .serializers import AddToCartSerializer, CartSerializer, QuantitySerializer


def cart_response(user, status_code=status.HTTP_200_OK):
    """Every cart endpoint returns the whole cart, so the page can redraw from one response."""
    items = list(user.cart_items.select_related("product__category", "product__seller"))
    subtotal = sum(item.product.price * item.quantity for item in items)
    shipping = shipping_for(subtotal) if items else 0
    cart = {
        "items": items,
        "count": sum(item.quantity for item in items),
        "subtotal": subtotal,
        "shipping": shipping,
        "total": subtotal + shipping,
    }
    return Response(CartSerializer(cart).data, status=status_code)


def check_stock(product, quantity):
    # Only a friendly early warning. Checkout does the real check, under a lock.
    if quantity > product.stock:
        raise Conflict(f"Only {product.stock} of {product.name} left." if product.stock else f"{product.name} is sold out.")


class CartView(APIView):
    @extend_schema(responses=CartSerializer)
    def get(self, request):
        return cart_response(request.user)


class CartItemsView(APIView):
    @extend_schema(request=AddToCartSerializer, responses={201: CartSerializer})
    def post(self, request):
        """Adds a product, or increases its quantity if it's already in the cart."""
        serializer = AddToCartSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        product = serializer.validated_data["product"]

        with transaction.atomic():
            # Locking the user makes two quick clicks take turns, so neither is lost.
            User.objects.select_for_update().get(pk=request.user.pk)
            item = CartItem.objects.filter(user=request.user, product=product).first()
            item = item or CartItem(user=request.user, product=product, quantity=0)
            item.quantity += serializer.validated_data["quantity"]
            check_stock(product, item.quantity)
            item.save()
        return cart_response(request.user, status.HTTP_201_CREATED)


class CartItemView(APIView):
    def get_item(self, request, pk):
        # Filtering by user means someone else's item is simply "not found".
        return get_object_or_404(CartItem.objects.select_related("product"), pk=pk, user=request.user)

    @extend_schema(request=QuantitySerializer, responses=CartSerializer)
    def patch(self, request, pk):
        item = self.get_item(request, pk)
        serializer = QuantitySerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        check_stock(item.product, serializer.validated_data["quantity"])
        item.quantity = serializer.validated_data["quantity"]
        item.save()
        return cart_response(request.user)

    @extend_schema(responses=CartSerializer)
    def delete(self, request, pk):
        self.get_item(request, pk).delete()
        return cart_response(request.user)
