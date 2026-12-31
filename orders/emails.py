"""
Emails about orders. They are sent after the database transaction is saved, so nobody is told
about an order that didn't happen. A mail problem is logged and never breaks the order itself.
"""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.template.loader import render_to_string

from accounts.models import User
from web.models import current_store

logger = logging.getLogger(__name__)


def send_email(to, subject, **context):
    context = {"store": current_store(), "site_url": settings.SITE_URL, "subject": subject, **context}

    def send():
        try:
            send_mail(
                subject,
                render_to_string("email/order.txt", context),
                settings.DEFAULT_FROM_EMAIL,
                [to],
                html_message=render_to_string("email/order.html", context),
            )
        except Exception:
            logger.exception("Email not sent: %s", subject)

    transaction.on_commit(send)


def admins_with(permission):
    """The admins who should hear about something, such as "orders.view_order"."""
    return [admin for admin in User.objects.filter(is_staff=True, is_active=True) if admin.has_perm(permission)]


def _to_customer(order, subject, message):
    send_email(order.user.email, subject, name=order.full_name, message=message, order=order,
          items=list(order.items.all()), link=f"{settings.SITE_URL}/orders/{order.number}/", link_text="View your order")


def order_paid(order):
    _to_customer(order, f"Order {order.number} confirmed", "Thank you for your order. We've received your payment and are getting it ready.")
    if settings.MULTIPLE_SELLERS:
        by_seller = {}
        for item in order.items.select_related("seller"):
            by_seller.setdefault(item.seller, []).append(item)
        for seller, items in by_seller.items():
            send_email(seller.email, f"New sale: order {order.number}", name=seller.name, items=items,
                  message="A customer has paid for these items. Please get them ready to ship.",
                  link=f"{settings.SITE_URL}/seller/", link_text="Open the seller desk")
    for admin in admins_with("orders.view_order"):
        send_email(admin.email, f"New order to ship: {order.number}", name=admin.name, order=order, items=list(order.items.all()),
                   message="A customer has paid for this order. Open it to book a courier and print the label.",
                   link=f"{settings.SITE_URL}/manage/orders/{order.number}/", link_text="Open the order")


def order_shipped(order):
    tracking = f" with {order.courier}" if order.courier else ""
    tracking += f". Tracking number: {order.tracking_number}" if order.tracking_number else ""
    _to_customer(order, f"Order {order.number} is on its way", f"Your order has shipped{tracking}." + (f" Follow your parcel: {order.tracking_url}" if order.tracking_url else ""))


def order_cancelled(order):
    _to_customer(order, f"Order {order.number} cancelled", "Your order is cancelled. We'll refund the full amount to your original payment method.")


def order_returned(order):
    _to_customer(order, f"Return received for order {order.number}", "We've received your return. We'll refund the full amount to your original payment method.")


def order_refunded(order):
    _to_customer(order, f"Refund sent for order {order.number}", "We've sent your refund. Banks usually take 5 to 7 working days to show it.")
