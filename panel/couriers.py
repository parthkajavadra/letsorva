"""Booking couriers from an order's page. The rules are in shipping/services.py."""
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_POST
from rest_framework.exceptions import APIException

from orders.models import Order
from shipping import services
from shipping.couriers import active_courier, courier_named
from shipping.models import Shipment

from .access import staff_only
from .forms import ParcelForm


def courier_details(request, order):
    """What the courier part of the order page shows. Prices are fetched only when asked for."""
    courier = active_courier()
    shipment = services.active_shipment(order)
    asked = "weight" in request.GET
    if shipment:
        form, parcel = None, services.parcel_of(shipment)
        asked = asked or "prices" in request.GET
    else:
        form = ParcelForm(request.GET if asked else None, initial=services.suggested_parcel(order))
        parcel = form.cleaned_data if asked and form.is_valid() else None

    offers = None
    can_book = courier and order.status == Order.Status.PAID and not (shipment and shipment.is_booked)
    if can_book and asked and parcel and request.user.has_perm("orders.change_order"):
        try:
            offers = services.quotes(order, parcel)
        except APIException as error:
            messages.error(request, error.detail)
    return {
        "courier_connected": bool(courier), "practice": bool(courier) and courier.name == "test",
        "shipment": shipment, "parcel_form": form, "parcel": parcel, "offers": offers,
    }


def book(request, order, shipment):
    form = ParcelForm(request.POST)
    try:
        price = Decimal(request.POST.get("price", ""))
    except InvalidOperation:
        price = None
    if not form.is_valid() or price is None:
        return messages.error(request, "Check the weight and size, then choose a courier.")
    booked = services.book(order, form.cleaned_data, request.POST.get("courier", ""), price)
    if booked.pickup_booked:
        messages.success(request, f"{booked.courier} is booked and will collect the parcel. Now print the label.")
    else:
        messages.warning(request, f"{booked.courier} is booked, but asking for the pickup failed. Try the pickup again below.")


def ask_pickup(request, order, shipment):
    services.retry_pickup(shipment)
    messages.success(request, "Pickup booked.")


def cancel(request, order, shipment):
    services.cancel_booking(shipment)
    messages.success(request, "Courier booking cancelled." + (
        " Shiprocket returns the money to your balance in a few working days." if shipment.awb and shipment.provider == "shiprocket" else ""))


def track(request, order, shipment):
    services.check_tracking(shipment)
    messages.success(request, "Checked with the courier.")


def practice(request, order, shipment):
    services.practice_step(shipment)


ACTIONS = {"book": book, "pickup": ask_pickup, "cancel": cancel, "track": track, "practice": practice}


@require_POST
@staff_only("orders.change_order")
def courier_action(request, number):
    order = get_object_or_404(Order, number=number)
    shipment = services.active_shipment(order)
    action = request.POST.get("action")
    try:
        if action in ACTIONS and (shipment or action == "book"):
            ACTIONS[action](request, order, shipment)
    except APIException as error:
        messages.error(request, error.detail)
    return redirect("panel-order", number)


@staff_only("orders.change_order")
def courier_labels(request):
    """The official labels, as a PDF from the courier service, for ?order=…&order=…"""
    numbers = request.GET.getlist("order")[:50]
    shipments = list(Shipment.objects.filter(order__number__in=numbers, state=Shipment.State.BOOKED, provider="shiprocket").order_by("order_id"))
    back = redirect("panel-order", numbers[0]) if len(numbers) == 1 and shipments else redirect("panel-orders")
    if not shipments:
        messages.error(request, "Choose orders with a booked courier.")
        return back
    try:
        return redirect(courier_named("shiprocket").label_url(shipments))
    except APIException as error:
        messages.error(request, error.detail)
        return back
