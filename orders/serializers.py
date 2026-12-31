from django.core.validators import RegexValidator
from rest_framework import serializers

from .models import Order, OrderItem
from .phones import mobile_number
from .states import STATES, state_code


class CheckoutSerializer(serializers.ModelSerializer):
    phone = serializers.CharField(max_length=20)
    pincode = serializers.CharField(validators=[RegexValidator(r"^[1-9][0-9]{5}$", "Enter a 6-digit PIN code.")])
    expected_total = serializers.DecimalField(max_digits=14, decimal_places=2, required=False)

    class Meta:
        model = Order
        fields = ["full_name", "phone", "address", "city", "state", "pincode", "expected_total"]

    def validate_phone(self, phone):
        # Couriers call this number, so a missing digit means a failed delivery.
        if not mobile_number(phone):
            raise serializers.ValidationError("Enter a 10-digit mobile number.")
        return phone

    def validate_state(self, state):
        # GST depends on the state, so it must be one that exists.
        code = state_code(state)
        if code is None:
            raise serializers.ValidationError("Choose a state from the list.")
        return STATES[code]


class OrderItemSerializer(serializers.ModelSerializer):
    line_total = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)

    product_slug = serializers.SerializerMethodField()

    class Meta:
        model = OrderItem
        fields = ["product_name", "product_slug", "unit_price", "quantity", "line_total"]

    def get_product_slug(self, item) -> str | None:
        """For a link to the product. Null once it is deleted or hidden."""
        return item.product.slug if item.product and item.product.is_active else None


class OrderSerializer(serializers.ModelSerializer):
    items = OrderItemSerializer(many=True, read_only=True)
    status_label = serializers.CharField(source="get_status_display", read_only=True)
    subtotal = serializers.DecimalField(max_digits=14, decimal_places=2, read_only=True)
    refund = serializers.SerializerMethodField()
    documents = serializers.SerializerMethodField()

    class Meta:
        model = Order
        fields = [
            "number", "status", "status_label", "subtotal", "shipping", "total", "items", "created_at",
            "courier", "tracking_number", "tracking_url", "refund", "documents",
            "full_name", "phone", "address", "city", "state", "pincode",
        ]

    def get_documents(self, order) -> list[str]:
        """Which can be opened: "invoice", "credit_note"."""
        return sorted((document.kind for document in order.documents.all()), reverse=True)

    def get_refund(self, order) -> str | None:
        """"due", "sent" or null."""
        payment = getattr(order, "payment", None)
        return {"refund_due": "due", "refunded": "sent"}.get(payment.status) if payment else None


class SaleSerializer(serializers.ModelSerializer):
    """What a seller sees: their own item and where to send it, not the rest of the order."""

    order = serializers.CharField(source="order.number")
    status = serializers.CharField(source="order.status")
    status_label = serializers.CharField(source="order.get_status_display")
    ordered_at = serializers.DateTimeField(source="order.created_at")
    ship_to = serializers.SerializerMethodField()
    line_total = serializers.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        model = OrderItem
        fields = ["id", "order", "status", "status_label", "ordered_at", "product_name", "quantity", "line_total", "ship_to"]

    def get_ship_to(self, item) -> str:
        o = item.order
        return f"{o.full_name}, {o.address}, {o.city}, {o.state} {o.pincode}"
