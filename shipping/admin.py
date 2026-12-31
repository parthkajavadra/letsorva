from django.contrib import admin

from .models import Shipment


@admin.register(Shipment)
class ShipmentAdmin(admin.ModelAdmin):
    """Read-only here. Book and cancel couriers in the panel, on the order's page."""

    list_display = ["reference", "courier", "awb", "state", "status_text", "cost", "created_at"]
    list_filter = ["state", "provider"]
    search_fields = ["reference", "awb"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
