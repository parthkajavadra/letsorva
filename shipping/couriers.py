"""
Everything specific to one courier service. Each class has the same methods, so the rest of the
code doesn't care which one is active. To add another service, write one more class here.

Shiprocket's documentation: https://apidocs.shiprocket.in/
"""
import hashlib
import logging
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils import timezone
from rest_framework.exceptions import APIException

from letsorva.exceptions import Conflict
from orders.phones import mobile_number

logger = logging.getLogger(__name__)


class CourierRefused(Conflict):
    """The service answered "no", so nothing was done."""


class CourierUnavailable(APIException):
    """No clear answer. The request may or may not have worked, so check before trying again."""

    status_code = 503
    default_detail = "The courier service didn't answer. Nothing is lost: try again in a minute."
    default_code = "courier_unavailable"


@dataclass
class Offer:
    id: str
    name: str
    price: Decimal
    days: str = ""
    recommended: bool = False


@dataclass
class Booking:
    awb: str
    courier: str
    cost: Decimal | None = None


@dataclass
class Update:
    status_id: int
    text: str
    at: datetime | None = None


def dig(data, *keys):
    """dig(reply, "response", "data") is reply["response"]["data"], or None if any part is missing."""
    for key in keys:
        data = data.get(key) if isinstance(data, dict) else None
    return data


def to_money(value):
    try:
        amount = Decimal(str(value))
        return amount.quantize(Decimal("0.01")) if amount.is_finite() and amount > 0 else None
    except InvalidOperation:
        return None


def to_time(text, pattern="%Y-%m-%d %H:%M:%S"):
    """Shiprocket's times are Indian time, without saying so."""
    try:
        return timezone.make_aware(datetime.strptime(str(text)[:19], pattern))
    except ValueError:
        return None


def read_update(status_id, label, scans):
    """Shiprocket's status and list of scans, as an Update. None if there is no usable status."""
    try:
        status_id = int(status_id)
    except (TypeError, ValueError):
        return None
    if not 0 < status_id < 1000:
        return None
    scans = [scan for scan in scans if isinstance(scan, dict)] if isinstance(scans, list) else []
    times = [to_time(scan.get("date")) for scan in scans if str(scan.get("sr-status")) == str(status_id)]
    return Update(status_id, str(label or ""), max(filter(None, times), default=None))


class TestCourier:
    """Pretends to be a courier service, so you can practise without an account or money."""

    name = "test"
    __test__ = False

    def quotes(self, order, parcel):
        kilos = -(-parcel["weight"] // 500)  # couriers charge per started half kilo
        return [
            Offer("1", "Practice Surface", Decimal(45 * kilos), "5", recommended=True),
            Offer("2", "Practice Express", Decimal(80 * kilos), "2"),
        ]

    def create(self, shipment):
        return f"test-{shipment.reference}", f"test-{shipment.reference}", None

    def find_booking(self, shipment):
        return None

    def assign(self, shipment, offer):
        return Booking(f"TEST{shipment.pk:08}", offer.name, offer.price)

    def book_pickup(self, shipment):
        return timezone.now() + timedelta(days=1)

    def cancel(self, shipment):
        pass

    def track(self, shipment):
        return None

    def tracking_url(self, awb):
        return ""


class Shiprocket:
    name = "shiprocket"
    url = "https://apiv2.shiprocket.in/v1/external"

    # --- Talking to Shiprocket ---
    def _token(self, fresh=False):
        """Signing in gives a token that works for about ten days, so it is kept and reused."""
        account = f"{settings.SHIPROCKET_EMAIL}:{settings.SHIPROCKET_PASSWORD}"
        key = "shiprocket-token-" + hashlib.sha256(account.encode()).hexdigest()[:20]
        token = None if fresh else cache.get(key)
        if not token:
            reply = self._send("POST", "/auth/login", timeout=8, json={
                "email": settings.SHIPROCKET_EMAIL, "password": settings.SHIPROCKET_PASSWORD,
            })
            if 400 <= reply.status_code < 500 and reply.status_code != 429:
                raise CourierRefused("Shiprocket didn't accept the email and password in .env. Use the ones of your API user.")
            token = dig(self._read(reply, "/auth/login"), "token")
            if not token:
                raise CourierUnavailable()
            cache.set(key, token, 8 * 24 * 60 * 60)
        return token

    def _send(self, method, path, **options):
        try:
            return requests.request(method, self.url + path, **options)
        except requests.RequestException as error:
            # Only the kind of error: the full text could contain an address or a password.
            logger.error("Shiprocket %s failed: %s", path, type(error).__name__)
            raise CourierUnavailable()

    def _read(self, reply, path):
        try:
            data = reply.json() if reply.content else {}
        except ValueError:
            data = None
        if reply.status_code == 429 or reply.status_code >= 500 or (reply.ok and not isinstance(data, dict)):
            logger.error("Shiprocket %s answered %s", path, reply.status_code)
            raise CourierUnavailable()
        if not reply.ok:
            raise CourierRefused(self._reason(data))
        return data

    @staticmethod
    def _reason(data, fallback="It gave no reason."):
        reason = dig(data, "message") or dig(data, "error") or fallback
        errors = dig(data, "errors")
        if isinstance(errors, dict):
            first = next(iter(errors.values()), "")
            reason = f"{reason} {first[0] if isinstance(first, list) and first else first}"
        return f"Shiprocket said: {reason}"[:300]

    def _call(self, method, path, timeout=10, **options):
        for fresh in (False, True):
            headers = {"Authorization": f"Bearer {self._token(fresh)}"}
            reply = self._send(method, path, timeout=timeout, headers=headers, **options)
            if reply.status_code != 401:  # 401: the token ran out, so sign in again, once
                break
        return self._read(reply, path)

    def _pickup_place(self):
        """The pickup address in your Shiprocket account: the named one, or the main one."""
        wanted = settings.SHIPROCKET_PICKUP_LOCATION
        key = "shiprocket-pickup-" + hashlib.sha256(f"{settings.SHIPROCKET_EMAIL}:{wanted}".encode()).hexdigest()[:20]
        place = cache.get(key)
        if place is None:
            places = dig(self._call("GET", "/settings/company/pickup"), "data", "shipping_address") or []
            if wanted:
                found = [p for p in places if p.get("pickup_location") == wanted]
            else:
                found = [p for p in places if p.get("is_primary_location")] or places[:1]
            if not found:
                raise CourierRefused(
                    f"Your Shiprocket account has no pickup address called “{wanted}”." if wanted
                    else "Add your pickup address in Shiprocket first (Settings, Pickup Addresses).")
            place = {"name": found[0]["pickup_location"], "pincode": found[0]["pin_code"]}
            cache.set(key, place, 10 * 60)
        return place

    # --- What the shop needs ---
    @staticmethod
    def _phone(order):
        phone = mobile_number(order.phone)
        if not phone:
            raise CourierRefused(f"{order.phone} isn't a 10-digit mobile number, so the courier couldn't call the customer. Ask them for the right number, then ship it yourself below.")
        return phone

    def quotes(self, order, parcel):
        self._phone(order)  # better to hear it now than after choosing a courier
        data = self._call("GET", "/courier/serviceability/", params={
            "pickup_postcode": self._pickup_place()["pincode"], "delivery_postcode": order.pincode, "cod": 0,
            "weight": parcel["weight"] / 1000, "declared_value": str(order.total), "is_return": 0,
            "length": parcel["length"], "breadth": parcel["width"], "height": parcel["height"],
        })
        best = str(dig(data, "data", "recommended_courier_company_id"))
        offers = []
        for row in dig(data, "data", "available_courier_companies") or []:
            price = to_money(row.get("rate"))
            if price and not row.get("blocked"):
                number = str(row["courier_company_id"])
                offers.append(Offer(number, row["courier_name"], price, str(row.get("estimated_delivery_days") or ""), number == best))
        return sorted(offers, key=lambda offer: offer.price)

    def create(self, shipment):
        """Adds the order to Shiprocket. Costs nothing, and repeating it returns the first one."""
        order = shipment.order
        first, _, last = order.full_name.strip().partition(" ")
        items = [{
            "name": item.product_name, "sku": f"P{item.product_id}" if item.product_id else f"I{item.pk}",
            "units": item.quantity, "selling_price": str(item.unit_price),
        } for item in order.items.all()]
        data = self._call("POST", "/orders/create/adhoc", json={
            "order_id": shipment.reference,
            "order_date": timezone.localtime(order.created_at).strftime("%Y-%m-%d %H:%M"),
            "pickup_location": self._pickup_place()["name"],
            "billing_customer_name": first, "billing_last_name": last, "billing_address": order.address,
            "billing_city": order.city[:30], "billing_state": order.state, "billing_country": "India",
            "billing_pincode": order.pincode, "billing_email": order.user.email,
            "billing_phone": self._phone(order),
            "shipping_is_billing": True, "order_items": items, "payment_method": "Prepaid",
            "sub_total": str(order.subtotal), "shipping_charges": str(order.shipping),
            "weight": shipment.weight / 1000, "length": shipment.length, "breadth": shipment.width, "height": shipment.height,
        })
        if not data.get("order_id") or not data.get("shipment_id"):
            raise CourierRefused(self._reason(data))
        booking = Booking(str(data["awb_code"]), str(data.get("courier_name") or "")) if data.get("awb_code") else None
        return str(data["order_id"]), str(data["shipment_id"]), booking

    def find_booking(self, shipment):
        """Did an earlier attempt already book a courier?"""
        data = self._call("GET", f"/shipments/{shipment.provider_shipment_id}")
        awb = dig(data, "data", "awb")
        return Booking(str(awb), str(dig(data, "data", "courier") or "")) if awb else None

    def assign(self, shipment, offer):
        """Books the courier. This is the step that costs money."""
        data = self._call("POST", "/courier/assign/awb", timeout=20, json={
            "shipment_id": int(shipment.provider_shipment_id), "courier_id": int(offer.id),
        })
        details = dig(data, "response", "data")
        if data.get("awb_assign_status") == 1 and dig(details, "awb_code"):
            return Booking(str(details["awb_code"]), details.get("courier_name") or offer.name, to_money(details.get("freight_charges")))
        if data.get("status_code") == 350:
            raise CourierRefused("Your Shiprocket balance is too low. Recharge it in Shiprocket, then try again.")
        raise CourierRefused(self._reason({"message": dig(details, "awb_assign_error") or data.get("message"), "error": data.get("error")}))

    def book_pickup(self, shipment):
        """Asks the courier to come. Returns when, if Shiprocket says."""
        try:
            data = self._call("POST", "/courier/generate/pickup", json={"shipment_id": [int(shipment.provider_shipment_id)]})
        except CourierRefused as error:
            if "already in pickup queue" in str(error.detail).lower():
                return None
            raise
        if data.get("pickup_status") != 1:
            raise CourierRefused(self._reason({"message": data.get("message") or dig(data, "response", "data")}))
        return to_time(dig(data, "response", "pickup_scheduled_date"))

    def label_url(self, shipments):
        """The address of a PDF with the official labels."""
        data = self._call("POST", "/courier/generate/label", timeout=25, json={
            "shipment_id": [int(shipment.provider_shipment_id) for shipment in shipments],
        })
        url = str(data.get("label_url") or "")
        if data.get("label_created") != 1 or not url.startswith("https://"):
            raise CourierRefused(self._reason({"message": data.get("response") or data.get("message")}))
        if data.get("not_created"):
            raise CourierRefused("Shiprocket couldn't make every label. Open the orders one at a time.")
        return url

    def cancel(self, shipment):
        self._call("POST", "/orders/cancel", timeout=20, json={"ids": [int(shipment.provider_order_id)]})

    def track(self, shipment):
        found = dig(self._call("GET", f"/courier/track/awb/{shipment.awb}"), "tracking_data")
        parcels = dig(found, "shipment_track")
        label = parcels[0].get("current_status") if isinstance(parcels, list) and parcels else ""
        return read_update(dig(found, "shipment_status"), label, dig(found, "shipment_track_activities"))

    def tracking_url(self, awb):
        return f"https://shiprocket.co/tracking/{awb}"


def active_courier():
    """Shiprocket when its details are set, otherwise practice (development only), otherwise None."""
    if settings.SHIPROCKET_EMAIL and settings.SHIPROCKET_PASSWORD:
        return Shiprocket()
    return TestCourier() if settings.ALLOW_TEST_COURIER else None


def courier_named(name):
    if name == "shiprocket" and settings.SHIPROCKET_EMAIL and settings.SHIPROCKET_PASSWORD:
        return Shiprocket()
    if name == "test" and settings.ALLOW_TEST_COURIER:
        return TestCourier()
    raise CourierRefused("This parcel was booked with a courier service that isn't connected now.")
