from django.conf import settings
from django.db import models

from orders.models import Order


class HelpRequest(models.Model):
    """A customer's complaint or question about one order."""

    class Reason(models.TextChoices):
        NOT_ARRIVED = "not_arrived", "It hasn't arrived"
        DAMAGED = "damaged", "It arrived damaged"
        WRONG_ITEM = "wrong_item", "I got the wrong item"
        RETURN = "return", "I want to return it"
        REFUND = "refund", "A question about my refund"
        OTHER = "other", "Something else"

    class Status(models.TextChoices):
        WAITING = "waiting", "Waiting for the shop"
        ANSWERED = "answered", "Answered"
        CLOSED = "closed", "Closed"

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="help_requests")
    reason = models.CharField(max_length=12, choices=Reason)
    status = models.CharField(max_length=10, choices=Status, default=Status.WAITING)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-id"]

    def __str__(self):
        return f"Request {self.pk}: {self.get_reason_display()}"


class Message(models.Model):
    help_request = models.ForeignKey(HelpRequest, on_delete=models.CASCADE, related_name="messages")
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    from_shop = models.BooleanField()
    text = models.TextField(max_length=2000)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["id"]
