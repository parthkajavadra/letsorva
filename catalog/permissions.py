from django.conf import settings
from rest_framework.permissions import SAFE_METHODS, BasePermission


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        return request.method in SAFE_METHODS or bool(request.user and request.user.is_staff)


class ProductPermission(BasePermission):
    """
    Anyone can look. With one shop, only admins change products. With several sellers, approved
    sellers create products and change only their own, and admins can change any.
    """

    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return True
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if not settings.MULTIPLE_SELLERS:
            return user.is_staff
        # Only sellers create, because a product always belongs to a seller.
        return (user.is_seller and user.seller_approved) or (user.is_staff and view.action != "create")

    def has_object_permission(self, request, view, product):
        if request.method in SAFE_METHODS:
            return True
        return request.user.is_staff or product.seller_id == request.user.id
