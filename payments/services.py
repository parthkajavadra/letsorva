"""
Moving an order from "awaiting payment" to "paid", safely, however many times we're told.
"""
import logging

from django.db import transaction

from letsorva.exceptions import Conflict
from orders import emails
from orders.models import Order

from .gateways import active_gateway, gateway_named
from .models import Payment

logger = logging.getLogger(__name__)


def start_payment(order):
    """Creates the payment, or returns the existing one if the customer clicks Pay again."""
    if order.status != Order.Status.PENDING:
        raise Conflict(f"This order is already {order.status}.")

    payment = Payment.objects.filter(order=order).first()
    if payment:
        return payment

    # The call to the provider happens outside any transaction: it can take seconds, and
    # holding database locks that long would block other customers.
    gateway = active_gateway()
    provider_order_id = gateway.create_order(order)

    # If two requests got this far, one row wins and both use it. The loser's provider order
    # is never shown to anyone, so it can't be paid.
    payment, _ = Payment.objects.get_or_create(
        order=order,
        defaults={"gateway": gateway.name, "amount": order.total, "provider_order_id": provider_order_id},
    )
    return payment


@transaction.atomic
def mark_paid(payment, provider_payment_id):
    """
    The only place an order becomes paid. Both the customer's browser and the provider's webhook
    report each payment, in any order and maybe repeatedly. Only the first report has an effect.

    Call this only after verifying the payment. Returns True if this call made the change.
    """
    # Same lock as cancel_order(), so paying and cancelling can't happen at the same moment.
    order = Order.objects.select_for_update().get(pk=payment.order_id)
    payment = Payment.objects.select_for_update().get(pk=payment.pk)

    if payment.status != Payment.Status.CREATED:
        return False

    payment.provider_payment_id = provider_payment_id
    if order.status == Order.Status.PENDING:
        payment.status = Payment.Status.CAPTURED
        order.status = Order.Status.PAID
        order.save()
        emails.order_paid(order)
    else:
        # The order was cancelled and its stock given back, but the money still arrived.
        payment.status = Payment.Status.REFUND_DUE
        logger.warning("Refund due: %s was paid after it was cancelled.", order.number)
        emails.order_cancelled(order)
    payment.save()
    return True


def request_refund(order):
    """Called by cancel_order() and return_order(), inside their transaction, with the order locked."""
    Payment.objects.filter(order=order, status=Payment.Status.CAPTURED).update(status=Payment.Status.REFUND_DUE)


def send_refund(payment):
    """Returns the full amount. Safe to repeat: the provider refunds each payment only once."""
    if payment.status == Payment.Status.REFUNDED:
        return
    if payment.status != Payment.Status.REFUND_DUE:
        raise Conflict("Cancel the order or mark it as returned first.")

    refund_id = gateway_named(payment.gateway).refund(payment)

    with transaction.atomic():
        # The filter makes sure two admins clicking at once send only one email.
        changed = Payment.objects.filter(pk=payment.pk, status=Payment.Status.REFUND_DUE).update(
            status=Payment.Status.REFUNDED, provider_refund_id=refund_id
        )
        if changed:
            emails.order_refunded(payment.order)
