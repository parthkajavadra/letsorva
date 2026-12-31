from django.contrib import admin, messages
from rest_framework.exceptions import APIException

from .models import Payment
from .services import send_refund


@admin.register(Payment)
class PaymentAdmin(admin.ModelAdmin):
    """A record of what happened, so nothing here can be edited."""

    list_display = ["order", "gateway", "amount", "status", "created_at"]
    list_filter = ["status", "gateway"]
    list_select_related = ["order"]
    actions = ["refund"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def has_refund_permission(self, request):
        return request.user.has_perm("payments.change_payment")

    @admin.action(description="Send refund to the customer", permissions=["refund"])
    def refund(self, request, queryset):
        for payment in queryset.select_related("order__user"):
            try:
                send_refund(payment)
                self.message_user(request, f"{payment.order}: refund sent.")
            except APIException as error:
                self.message_user(request, f"{payment.order}: {error.detail}", messages.ERROR)
