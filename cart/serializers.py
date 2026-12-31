from rest_framework import serializers

from catalog.models import Product
from catalog.serializers import ProductSerializer

from .models import CartItem


class CartItemSerializer(serializers.ModelSerializer):
    product = ProductSerializer(read_only=True)
    line_total = serializers.SerializerMethodField()
    problem = serializers.SerializerMethodField()

    class Meta:
        model = CartItem
        fields = ["id", "product", "quantity", "line_total", "problem"]

    def get_line_total(self, item) -> str:
        return str(item.product.price * item.quantity)

    def get_problem(self, item) -> str | None:
        """Why this line can't be bought right now, or null."""
        if not item.product.can_be_bought:
            return "No longer available"
        if item.product.stock == 0:
            return "Sold out"
        if item.product.stock < item.quantity:
            return f"Only {item.product.stock} left"
        return None


class CartSerializer(serializers.Serializer):
    items = CartItemSerializer(many=True)
    count = serializers.IntegerField()
    subtotal = serializers.DecimalField(max_digits=14, decimal_places=2)
    shipping = serializers.DecimalField(max_digits=14, decimal_places=2)
    total = serializers.DecimalField(max_digits=14, decimal_places=2)


class AddToCartSerializer(serializers.Serializer):
    product = serializers.PrimaryKeyRelatedField(queryset=Product.objects.visible())
    quantity = serializers.IntegerField(min_value=1, max_value=1000, default=1)


class QuantitySerializer(serializers.Serializer):
    quantity = serializers.IntegerField(min_value=1, max_value=1000)
