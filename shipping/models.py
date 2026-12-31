from django.db import models

from orders.models import Order


class Shipment(models.Model):
    """One parcel booked with a courier service, for one order."""

    class State(models.TextChoices):
        BOOKING = "booking", "Not finished"
        BOOKED = "booked", "Booked"
        CANCELLED = "cancelled", "Cancelled"

    # Shipment status numbers: https://apidocs.shiprocket.in/guides/tracking-statuses/
    DELIVERED, CANCELLED_BY_COURIER, CAME_BACK = 7, 8, 10
    LABELS = {
        1: "Booked", 3: "Pickup booked", 4: "Pickup booked", 6: "On the way", 7: "Delivered", 8: "Cancelled",
        9: "Couldn't be delivered, coming back to you", 10: "Came back to you", 12: "Lost by the courier",
        13: "Pickup problem", 15: "Pickup moved to another time", 17: "Out for delivery", 18: "On the way",
        19: "Courier is coming to collect it", 20: "Pickup failed", 21: "Delivery attempt failed", 24: "Destroyed", 25: "Damaged",
        38: "At the hub near the customer", 42: "Picked up", 46: "Coming back to you", 76: "The courier can't find it",
    }
    # The courier has the parcel, or had it.
    MOVING = {6, 7, 9, 10, 12, 14, 17, 18, 21, 22, 23, 24, 25, 38, 39, 40, 41, 42, 44, 46, 76, 77, 78}
    # Nothing changes after these.
    FINAL = {7, 8, 10, 12, 14, 23, 24, 25, 44}
    # The owner should look at these.
    PROBLEMS = {9, 10, 12, 13, 14, 20, 21, 23, 24, 25, 39, 40, 41, 44, 46, 76, 77, 78}

    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="shipments")
    provider = models.CharField(max_length=20)
    # Our name for the booking. Repeating a request with the same reference can't create a second one.
    reference = models.CharField(max_length=40, unique=True)
    state = models.CharField(max_length=10, choices=State, default=State.BOOKING)
    # While a request to the courier service is running, nobody else may start one.
    busy_until = models.DateTimeField(null=True, blank=True)

    weight = models.PositiveIntegerField(help_text="Grams, with packing.")
    length = models.PositiveIntegerField(help_text="cm")
    width = models.PositiveIntegerField(help_text="cm")
    height = models.PositiveIntegerField(help_text="cm")

    provider_order_id = models.CharField(max_length=40, blank=True)
    provider_shipment_id = models.CharField(max_length=40, blank=True)
    courier = models.CharField(max_length=60, blank=True)
    awb = models.CharField("tracking number", max_length=80, blank=True, db_index=True)
    cost = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)
    pickup_booked = models.BooleanField(default=False)
    pickup_date = models.DateTimeField(null=True, blank=True)
    error = models.CharField(max_length=300, blank=True)

    status_id = models.PositiveSmallIntegerField(null=True, blank=True)
    status_text = models.CharField(max_length=80, blank=True)
    status_at = models.DateTimeField(null=True, blank=True)
    checked_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["order"], condition=~models.Q(state="cancelled"), name="one_active_shipment_per_order",
            ),
        ]

    @property
    def is_booked(self):
        return self.state == self.State.BOOKED

    @property
    def has_problem(self):
        return self.status_id in self.PROBLEMS

    @property
    def picked_up(self):
        return self.status_id in self.MOVING

    def __str__(self):
        return self.reference
