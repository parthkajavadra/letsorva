from django.contrib import admin, messages

from letsorva.exceptions import Conflict

from . import services
from .models import Order, OrderItem


class OrderItemInline(admin.TabularInline):
    model = OrderItem
    fields = readonly_fields = ["product_name", "seller", "unit_price", "quantity"]
    extra = 0
    can_delete = False

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    """
    To ship an order: open it, fill in the courier and tracking number, save, then run
    "Mark as shipped" from the list. Everything else is read-only, because status changes go
    through services.py, which enforces the rules.
    """

    list_display = ["number", "user", "status", "total", "created_at"]
    list_filter = ["status", "created_at"]
    list_select_related = ["user"]
    search_fields = ["number", "user__email"]
    inlines = [OrderItemInline]
    actions = ["mark_shipped", "mark_delivered", "cancel", "mark_returned"]

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_readonly_fields(self, request, obj=None):
        return [field.name for field in Order._meta.fields if field.name not in ("courier", "tracking_number")]

    def _each(self, request, orders, change):
        for order in orders:
            try:
                change(order)
            except Conflict as error:
                self.message_user(request, f"{order.number}: {error.detail}", messages.ERROR)

    @admin.action(description="Mark as shipped", permissions=["change"])
    def mark_shipped(self, request, queryset):
        self._each(request, queryset, lambda order: services.advance_order(order, Order.Status.SHIPPED))

    @admin.action(description="Mark as delivered", permissions=["change"])
    def mark_delivered(self, request, queryset):
        self._each(request, queryset, lambda order: services.advance_order(order, Order.Status.DELIVERED))

    @admin.action(description="Cancel, and queue a refund if paid", permissions=["change"])
    def cancel(self, request, queryset):
        self._each(request, queryset, services.cancel_order)

    @admin.action(description="Mark as returned, and queue a refund", permissions=["change"])
    def mark_returned(self, request, queryset):
        self._each(request, queryset, services.return_order)
