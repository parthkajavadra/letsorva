from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models

from catalog.models import Product


class CartItem(models.Model):
    """One product in one user's cart. A user's cart is simply all their CartItems."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="cart_items")
    product = models.ForeignKey(Product, on_delete=models.CASCADE)
    quantity = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["user", "product"], name="one_cart_row_per_product"),
        ]
