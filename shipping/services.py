"""
The rules for booking couriers and following parcels.

Booking costs money and Shiprocket has no test mode, so two things matter most here:
1. The booking is saved in our database before Shiprocket is asked. If the answer gets lost, trying
   again continues the same booking instead of paying for a second one.
2. Requests to Shiprocket never run inside a database transaction, because they can take seconds.
"""
from contextlib import contextmanager
from datetime import timedelta

from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from letsorva.exceptions import Conflict
from orders.models import Order
from orders.services import advance_order

from .couriers import CourierRefused, CourierUnavailable, Update, active_courier, courier_named
from .models import Shipment

ACTIVE = ~Q(state=Shipment.State.CANCELLED)
EWAY_BILL_FROM = 50_000  # from this value the law asks for an e-way bill, which Letsorva can't make


def active_shipment(order):
    return order.shipments.filter(ACTIVE).first()


def parcel_of(shipment):
    return {name: getattr(shipment, name) for name in ("weight", "length", "width", "height")}


def suggested_parcel(order):
    """Adds up the products' packed weight and size. Leaves out what isn't known."""
    items = [(item.product, item.quantity) for item in order.items.select_related("product")]
    known = lambda name: all(product and getattr(product, name) for product, _ in items)
    parcel = {}
    if known("packed_weight"):
        parcel["weight"] = sum(product.packed_weight * quantity for product, quantity in items)
    if known("packed_length") and known("packed_width") and known("packed_height"):
        # As if stacked in one box.
        parcel["length"] = max(product.packed_length for product, _ in items)
        parcel["width"] = max(product.packed_width for product, _ in items)
        parcel["height"] = sum(product.packed_height * quantity for product, quantity in items)
    return parcel


def check_can_book(order):
    if order.status != Order.Status.PAID:
        raise Conflict("Only a paid order that hasn't shipped can be booked.")
    if order.total >= EWAY_BILL_FROM:
        raise Conflict("Orders of ₹50,000 or more need an e-way bill. Book this one on the courier's own website, then enter the details here.")
    if len(order.address) > 190:
        raise Conflict("This address is too long for Shiprocket (190 letters). Book it on their website, then enter the details here.")


def quotes(order, parcel):
    """What each courier charges for this parcel, cheapest first."""
    check_can_book(order)
    courier = active_courier()
    return courier.quotes(order, parcel) if courier else []


@contextmanager
def _only_one_at_a_time(shipment):
    """Two clicks, or two people, can't send requests about the same parcel at the same time."""
    now = timezone.now()
    free = Q(busy_until=None) | Q(busy_until__lt=now)
    # The time limit is for a server that stops halfway.
    if not Shipment.objects.filter(free, pk=shipment.pk).update(busy_until=now + timedelta(minutes=2)):
        raise Conflict("This parcel is being handled right now. Wait a moment, then reload the page.")
    try:
        shipment.refresh_from_db()
        yield
    finally:
        Shipment.objects.filter(pk=shipment.pk).update(busy_until=None)


@transaction.atomic
def _start(order, parcel):
    """Returns this order's unfinished booking, or a new one, and whether it is new."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    check_can_book(order)
    shipment = active_shipment(order)
    if shipment:
        return shipment, False
    courier = active_courier()
    if courier is None:
        raise Conflict("No courier service is connected.")
    reference = f"{order.number}-{order.shipments.count() + 1}"
    return Shipment.objects.create(order=order, provider=courier.name, reference=reference, **parcel), True


def book(order, parcel, offer_id, price):
    """Books the courier the owner chose, at the price they saw, and asks for a pickup."""
    shipment, new = _start(order, parcel)
    sent = False  # has Shiprocket heard about this booking?
    try:
        with _only_one_at_a_time(shipment):
            if shipment.is_booked:
                raise Conflict("A courier is already booked for this order.")
            if shipment.state == Shipment.State.CANCELLED:
                raise Conflict("This booking was just cancelled. Reload the page.")
            courier = courier_named(shipment.provider)
            booking = courier.find_booking(shipment) if shipment.provider_shipment_id else None
            if not booking:
                offer = next((o for o in courier.quotes(shipment.order, parcel_of(shipment)) if o.id == offer_id), None)
                if offer is None:
                    raise Conflict("That courier isn't available any more. Choose another.")
                if offer.price != price:
                    raise Conflict(f"{offer.name} now costs ₹{offer.price}. Look at the prices again.")
                if not shipment.provider_shipment_id:
                    sent = True
                    shipment.provider_order_id, shipment.provider_shipment_id, booking = courier.create(shipment)
                    shipment.save(update_fields=["provider_order_id", "provider_shipment_id"])
                booking = booking or courier.assign(shipment, offer)
                booking.cost = booking.cost or offer.price
            _save_booking(shipment, booking, courier)
            _book_pickup(shipment, courier)
    except (Conflict, CourierUnavailable) as error:
        # Forget a new booking that Shiprocket never accepted, so the parcel can be changed.
        # If the answer is unknown, keep it: trying again must continue the same booking.
        untouched = Shipment.objects.filter(pk=shipment.pk, provider_shipment_id="", state=Shipment.State.BOOKING)
        if new and (not sent or isinstance(error, CourierRefused)):
            untouched.delete()
        else:
            Shipment.objects.filter(pk=shipment.pk, state=Shipment.State.BOOKING).update(error=str(error.detail)[:300])
        raise
    return shipment


@transaction.atomic
def _save_booking(shipment, booking, courier):
    order = Order.objects.select_for_update().get(pk=shipment.order_id)
    shipment.state, shipment.error = Shipment.State.BOOKED, ""
    shipment.awb, shipment.courier, shipment.cost = booking.awb, booking.courier[:60] or "Courier", booking.cost
    shipment.save(update_fields=["state", "error", "awb", "courier", "cost"])
    order.courier, order.tracking_number = shipment.courier, shipment.awb
    order.tracking_url = courier.tracking_url(shipment.awb)
    order.save()


def _book_pickup(shipment, courier):
    """The courier is already paid for, so a pickup problem is noted and can be retried alone."""
    try:
        shipment.pickup_date = courier.book_pickup(shipment)
        shipment.pickup_booked, shipment.error = True, ""
    except (CourierRefused, CourierUnavailable) as error:
        shipment.error = str(error.detail)[:300]
    shipment.save(update_fields=["pickup_date", "pickup_booked", "error"])


def retry_pickup(shipment):
    with _only_one_at_a_time(shipment):
        if not shipment.is_booked or shipment.pickup_booked:
            raise Conflict("There is no pickup to ask for.")
        _book_pickup(shipment, courier_named(shipment.provider))
    if shipment.error:
        raise CourierRefused(shipment.error)


def cancel_booking(shipment):
    """Cancels with the courier service first, and only then here."""
    with _only_one_at_a_time(shipment):
        if shipment.state == Shipment.State.CANCELLED:
            return
        if shipment.picked_up or shipment.order.status != Order.Status.PAID:
            raise Conflict("The courier already has this parcel, so the booking can't be cancelled.")
        courier = courier_named(shipment.provider)
        if not shipment.provider_order_id:
            # We never heard whether Shiprocket got it. Repeating the request finds out.
            shipment.provider_order_id, shipment.provider_shipment_id, _ = courier.create(shipment)
            shipment.save(update_fields=["provider_order_id", "provider_shipment_id"])
        courier.cancel(shipment)
        with transaction.atomic():
            _mark_cancelled(shipment)


def _mark_cancelled(shipment):
    """Call inside a transaction."""
    order = Order.objects.select_for_update().get(pk=shipment.order_id)
    Shipment.objects.filter(pk=shipment.pk).update(state=Shipment.State.CANCELLED, error="")
    if order.status == Order.Status.PAID:
        order.courier = order.tracking_number = order.tracking_url = ""
        order.save()


@transaction.atomic
def apply_update(shipment, update):
    """
    Saves what the courier says and moves the order along. Updates can come twice or in the wrong
    order, so an older one never replaces a newer one, and orders only ever move forward.
    """
    order = Order.objects.select_for_update().get(pk=shipment.order_id)
    shipment = Shipment.objects.select_for_update().get(pk=shipment.pk)
    if not shipment.is_booked or shipment.status_id in Shipment.FINAL:
        return
    if shipment.status_at and update.status_id not in Shipment.FINAL and (update.at is None or update.at < shipment.status_at):
        return

    shipment.status_id = update.status_id
    shipment.status_text = Shipment.LABELS.get(update.status_id) or update.text.capitalize()[:80]
    shipment.status_at = update.at or shipment.status_at
    shipment.save(update_fields=["status_id", "status_text", "status_at"])

    if shipment.status_id == Shipment.CANCELLED_BY_COURIER and order.status == Order.Status.PAID:
        return _mark_cancelled(shipment)
    if shipment.picked_up and order.status == Order.Status.PAID:
        order = advance_order(order, Order.Status.SHIPPED)
    if shipment.status_id == Shipment.DELIVERED and order.status == Order.Status.SHIPPED:
        advance_order(order, Order.Status.DELIVERED)


def check_tracking(shipment):
    """Asks the courier service where the parcel is."""
    update = courier_named(shipment.provider).track(shipment)
    Shipment.objects.filter(pk=shipment.pk).update(checked_at=timezone.now())
    if update:
        apply_update(shipment, update)


def check_all_tracking(limit=50):
    """
    Shiprocket sends each update once and never repeats it. This asks about every parcel on its
    way that nobody asked about for three hours, so a missed update is found.
    """
    due = Shipment.objects.filter(
        Q(checked_at=None) | Q(checked_at__lt=timezone.now() - timedelta(hours=3)), state=Shipment.State.BOOKED,
        order__status__in=[Order.Status.PAID, Order.Status.SHIPPED],
    ).exclude(provider="test").exclude(status_id__in=Shipment.FINAL).order_by("checked_at", "pk")
    count = 0
    for shipment in due[:limit]:
        try:
            check_tracking(shipment)
            count += 1
        except CourierUnavailable:
            break  # the service is down, so the others would fail too
        except Conflict:
            Shipment.objects.filter(pk=shipment.pk).update(checked_at=timezone.now())
    return count


def practice_step(shipment):
    """Pretends the parcel moved on: picked up, out for delivery, delivered."""
    if shipment.provider != "test":
        raise Conflict("This is a real parcel. Its courier sends the updates.")
    courier_named("test")  # refuses on a live server
    following = {None: 42, 42: 17, 17: 7}.get(shipment.status_id)
    if following:
        apply_update(shipment, Update(following, "", timezone.now()))
