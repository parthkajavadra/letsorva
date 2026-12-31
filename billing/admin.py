from django.contrib import admin

from .models import Document


@admin.register(Document)
class DocumentAdmin(admin.ModelAdmin):
    """Read-only: the law doesn't allow changing an invoice. Returning an order makes a credit note."""

    list_display = ["number", "kind", "order", "buyer_name", "state", "total", "issued_at"]
    list_filter = ["kind"]
    search_fields = ["number", "order__number", "buyer_name"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
