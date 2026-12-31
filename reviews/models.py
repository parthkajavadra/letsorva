from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from catalog.models import Product
from orders.models import Order, OrderItem


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reviews")
    stars = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comment = models.TextField(max_length=1000, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(fields=["product", "user"], name="one_review_per_customer"),
            models.CheckConstraint(condition=models.Q(stars__gte=1, stars__lte=5), name="stars_from_1_to_5"),
        ]

    def __str__(self):
        return f"{self.stars} stars for {self.product}"


def may_review(user, product):
    """Only customers who received the product."""
    return user.is_authenticated and OrderItem.objects.filter(
        product=product, order__user=user, order__status=Order.Status.DELIVERED
    ).exists()
