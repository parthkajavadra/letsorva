from django.contrib import admin

from .models import HelpRequest


@admin.register(HelpRequest)
class HelpRequestAdmin(admin.ModelAdmin):
    """Read-only here. Answer requests in the panel, at /manage/complaints/."""

    list_display = ["id", "order", "reason", "status", "created_at"]
    list_filter = ["status", "reason"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
