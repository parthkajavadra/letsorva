from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as DjangoUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(DjangoUserAdmin):
    ordering = ["email"]
    list_display = ["email", "name", "role", "seller_approved", "is_staff", "is_active"]
    list_filter = ["role", "seller_approved", "is_staff", "is_active"]
    search_fields = ["email", "name"]
    fieldsets = [
        (None, {"fields": ["email", "password"]}),
        ("Profile", {"fields": ["name", "role", "seller_approved"]}),
        ("Access", {"fields": ["is_active", "is_staff", "is_superuser", "groups", "user_permissions"]}),
    ]
    add_fieldsets = [(None, {"classes": ["wide"], "fields": ["email", "name", "role", "password1", "password2"]})]
    actions = ["approve_sellers"]

    @admin.action(description="Approve selected sellers", permissions=["change"])
    def approve_sellers(self, request, queryset):
        count = queryset.filter(role=User.Role.SELLER).update(seller_approved=True)
        self.message_user(request, f"{count} seller(s) approved.")
