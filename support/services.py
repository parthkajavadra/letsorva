"""The rules for help requests, used by the customer's pages and the owner's panel."""
from django.conf import settings
from django.db import transaction

from orders.emails import admins_with, send_email
from orders.models import Order

from .models import HelpRequest, Message


def _tell_shop(help_request, text):
    for admin in admins_with("support.change_helprequest"):
        send_email(
            admin.email, f"Help request {help_request.pk} for order {help_request.order}", name=admin.name,
            message=f"{help_request.order.full_name} wrote ({help_request.get_reason_display()}): {text}",
            link=f"{settings.SITE_URL}/manage/complaints/{help_request.pk}/", link_text="Read and reply",
        )


@transaction.atomic
def ask(order, customer, reason, text):
    """Opens a request. If the order already has an open one, the message is added to it instead."""
    Order.objects.select_for_update().get(pk=order.pk)  # two clicks take turns, so only one request opens
    existing = order.help_requests.exclude(status=HelpRequest.Status.CLOSED).first()
    if existing:
        return customer_reply(existing, customer, text)
    help_request = HelpRequest.objects.create(order=order, reason=reason)
    Message.objects.create(help_request=help_request, author=customer, from_shop=False, text=text)
    _tell_shop(help_request, text)
    return help_request


@transaction.atomic
def customer_reply(help_request, customer, text):
    """Writing again also reopens a closed request."""
    Message.objects.create(help_request=help_request, author=customer, from_shop=False, text=text)
    help_request.status = HelpRequest.Status.WAITING
    help_request.save()
    _tell_shop(help_request, text)
    return help_request


@transaction.atomic
def shop_reply(help_request, admin, text):
    Message.objects.create(help_request=help_request, author=admin, from_shop=True, text=text)
    help_request.status = HelpRequest.Status.ANSWERED
    help_request.save()
    order = help_request.order
    send_email(
        order.user.email, f"Reply about your order {order}", name=order.full_name, message=text,
        link=f"{settings.SITE_URL}/help/{help_request.pk}/", link_text="Read and reply",
    )


def close(help_request):
    help_request.status = HelpRequest.Status.CLOSED
    help_request.save()
