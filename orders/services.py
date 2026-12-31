"""
The rules for orders. API views, admin actions and commands all call these functions,
so each rule exists in exactly one place.
"""
from datetime import timedelta

from django.conf import settings
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from accounts.models import User
from billing.services import invoice_when_shipped, take_back_invoice
from catalog.models import Product
from letsorva.exceptions import Conflict
from payments.services import request_refund

from . import emails
from .models import Order, OrderItem


def _check_no_courier_booked(order):
    # Otherwise a courier would collect, and charge for, a parcel nobody wants any more.
    if order.shipments.exclude(state="cancelled").exists():
        raise Conflict("A courier is already booked for this order. The shop has to cancel that booking first.")


def shipping_for(subtotal):
    return 0 if subtotal >= settings.FREE_SHIPPING_FROM else settings.SHIPPING_FEE


@transaction.atomic
def place_order(user, address, expected_total=None):
    """Turns the cart into an unpaid order and reserves the stock. All of it happens, or none."""
    # Two checkouts by the same user take turns; the second finds an empty cart.
    User.objects.select_for_update().get(pk=user.pk)

    quantities = dict(user.cart_items.values_list("product_id", "quantity"))
    if not quantities:
        raise Conflict("Your cart is empty.")

    # Locked in id order, so two overlapping checkouts can't wait on each other forever.
    products = list(
        Product.objects.select_related("seller").select_for_update(of=("self",))
        .filter(pk__in=quantities).order_by("pk")
    )

    for product in products:
        if not product.can_be_bought:
            raise Conflict(f"{product.name} is no longer available. Remove it from your cart.")
        if product.stock < quantities[product.pk]:
            raise Conflict(f"Only {product.stock} of {product.name} left. Update your cart.")

    # Prices come from the database, never from the browser. The browser only says what total
    # it showed, so nobody is charged a price they didn't see.
    subtotal = sum(product.price * quantities[product.pk] for product in products)
    shipping = shipping_for(subtotal)
    total = subtotal + shipping
    if expected_total is not None and expected_total != total:
        raise Conflict("The total changed since you opened this page. Review your cart and try again.")

    order = Order.objects.create(user=user, shipping=shipping, total=total, **address)
    for product in products:
        quantity = quantities[product.pk]
        # The calculation runs inside the database, so it never uses an out-of-date number.
        Product.objects.filter(pk=product.pk).update(stock=F("stock") - quantity)
        OrderItem.objects.create(
            order=order,
            seller_id=product.seller_id,
            product=product,
            product_name=product.name,
            unit_price=product.price,
            quantity=quantity,
            gst_rate=product.gst_rate,
            hsn_code=product.hsn_code,
        )

    user.cart_items.all().delete()
    return order


@transaction.atomic
def cancel_order(order, only_unpaid=False):
    """
    Cancels an order that hasn't shipped and puts its stock back. If it was paid, a refund is
    queued for an admin to send. Cancelling twice restocks only once.
    """
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status == Order.Status.CANCELLED:
        return order
    if order.status not in (Order.Status.PENDING, Order.Status.PAID):
        raise Conflict("This order has already shipped, so it can't be cancelled. You can return it instead.")
    if only_unpaid and order.status == Order.Status.PAID:
        raise Conflict("This order has been paid.")
    _check_no_courier_booked(order)
    was_paid = order.status == Order.Status.PAID

    for item in order.items.order_by("product_id"):
        if item.product_id:
            Product.objects.filter(pk=item.product_id).update(stock=F("stock") + item.quantity)
    order.status = Order.Status.CANCELLED
    order.save()
    if was_paid:
        take_back_invoice(order)
        request_refund(order)
        emails.order_cancelled(order)
    return order


# Which status an admin can move an order to, and from where.
NEXT_STATUS = {
    Order.Status.PAID: Order.Status.SHIPPED,
    Order.Status.SHIPPED: Order.Status.DELIVERED,
}


@transaction.atomic
def advance_order(order, new_status):
    order = Order.objects.select_for_update().get(pk=order.pk)
    if NEXT_STATUS.get(order.status) != new_status:
        raise Conflict(f"An order that is {order.status} can't become {new_status}.")
    order.status = new_status
    order.save()
    if new_status == Order.Status.SHIPPED:
        if not settings.MULTIPLE_SELLERS:
            invoice_when_shipped(order)
        emails.order_shipped(order)
    return order


@transaction.atomic
def ship_order(order, courier, tracking_number):
    """Saves the courier details and marks the order shipped, so the email always includes them."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    _check_no_courier_booked(order)
    order.courier, order.tracking_number, order.tracking_url = courier, tracking_number, ""
    order.save()
    return advance_order(order, Order.Status.SHIPPED)


@transaction.atomic
def return_order(order):
    """
    The parcel came back, so queue a refund. Stock isn't changed: someone has to look at the
    items first, then edit the product's stock if they can be sold again.
    """
    order = Order.objects.select_for_update().get(pk=order.pk)
    if order.status not in (Order.Status.SHIPPED, Order.Status.DELIVERED):
        raise Conflict(f"An order that is {order.status} can't be returned.")
    order.status = Order.Status.RETURNED
    order.save()
    take_back_invoice(order)
    request_refund(order)
    emails.order_returned(order)
    return order


def expire_unpaid_orders():
    """Cancels orders left unpaid too long, so abandoned checkouts don't hold stock forever."""
    cutoff = timezone.now() - timedelta(minutes=settings.UNPAID_ORDER_MINUTES)
    count = 0
    for order in Order.objects.filter(status=Order.Status.PENDING, created_at__lt=cutoff):
        try:
            cancel_order(order, only_unpaid=True)
            count += 1
        except Conflict:
            pass  # It was paid a moment ago.
    return count
