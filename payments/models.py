from django.db import models

from orders.models import Order


class Payment(models.Model):
    class Status(models.TextChoices):
        CREATED = "created", "Waiting for the customer"
        CAPTURED = "captured", "Money received"
        # The order was cancelled or returned after payment. An admin sends the money back.
        REFUND_DUE = "refund_due", "Refund due"
        REFUNDED = "refunded", "Refunded"

    # One-to-one: the database itself refuses a second payment for the same order.
    order = models.OneToOneField(Order, on_delete=models.PROTECT, related_name="payment")
    gateway = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    status = models.CharField(max_length=12, choices=Status, default=Status.CREATED)
    # The provider's names for this purchase and for the customer's actual payment.
    provider_order_id = models.CharField(max_length=80, unique=True)
    provider_payment_id = models.CharField(max_length=80, blank=True)
    provider_refund_id = models.CharField(max_length=80, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.order} ({self.status})"


class WebhookEvent(models.Model):
    """Every webhook we have handled. Providers resend events, and each must count only once."""

    event_id = models.CharField(max_length=100, unique=True)
    event_type = models.CharField(max_length=60)
    received_at = models.DateTimeField(auto_now_add=True)
