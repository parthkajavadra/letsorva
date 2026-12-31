from django.conf import settings
from django.db import models
from django.utils.crypto import get_random_string

from catalog.models import Product


def new_order_number():
    # Random rather than 1, 2, 3, so numbers don't reveal how many orders the store has.
    return "LS-" + get_random_string(10, "ABCDEFGHJKLMNPQRSTUVWXYZ23456789")


class Order(models.Model):
    class Status(models.TextChoices):
        PENDING = "pending", "Awaiting payment"
        PAID = "paid", "Paid"
        SHIPPED = "shipped", "Shipped"
        DELIVERED = "delivered", "Delivered"
        CANCELLED = "cancelled", "Cancelled"
        RETURNED = "returned", "Returned"

    number = models.CharField(max_length=20, unique=True, default=new_order_number, editable=False)
    # PROTECT: a user with orders can't be deleted, so order history survives.
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="orders")
    status = models.CharField(max_length=10, choices=Status, default=Status.PENDING)
    # total = the items + shipping
    shipping = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=14, decimal_places=2)

    full_name = models.CharField(max_length=120)
    phone = models.CharField(max_length=20)
    address = models.CharField(max_length=255)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=80)
    pincode = models.CharField(max_length=6)

    courier = models.CharField(max_length=60, blank=True)
    tracking_number = models.CharField(max_length=80, blank=True)
    tracking_url = models.URLField(blank=True, editable=False)  # filled in when a courier is booked here

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["status", "created_at"])]

    @property
    def subtotal(self):
        return self.total - self.shipping

    def __str__(self):
        return self.number


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="sales")
    # Copies, so renaming, repricing or deleting a product never rewrites a past order.
    product = models.ForeignKey(Product, on_delete=models.SET_NULL, null=True)
    product_name = models.CharField(max_length=160)
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    quantity = models.PositiveIntegerField()
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True)
    hsn_code = models.CharField(max_length=8, blank=True)

    class Meta:
        ordering = ["id"]

    @property
    def line_total(self):
        return self.unit_price * self.quantity


class IdempotencyKey(models.Model):
    """Remembers the answer to a request, so repeating the request repeats the answer."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    key = models.CharField(max_length=100)
    request_hash = models.CharField(max_length=64)
    response_status = models.PositiveSmallIntegerField(null=True)
    response_body = models.JSONField(null=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            # This constraint is what makes it work: the database accepts each key only once.
            models.UniqueConstraint(fields=["user", "key"], name="idempotency_key_once_per_user"),
        ]
