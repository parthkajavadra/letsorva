from django.contrib import admin

from .models import Review


@admin.register(Review)
class ReviewAdmin(admin.ModelAdmin):
    """Read or delete. Nobody can change what a customer wrote."""

    list_display = ["product", "user", "stars", "comment", "created_at"]
    list_filter = ["stars"]
    list_select_related = ["product", "user"]
    search_fields = ["product__name", "user__email", "comment"]

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False
