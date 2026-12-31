"""
Booking couriers and following parcels. Shiprocket is replaced by a pretend one that answers like
its documentation says, so no test can book a real courier.
"""
from datetime import timedelta
from io import StringIO
from unittest.mock import patch

import requests
from django.core import mail
from django.core.management import call_command
from django.test import override_settings
from django.utils import timezone

from catalog.models import Product
from orders import services as order_services
from orders.models import Order
from shipping import services
from shipping.models import Shipment

from .test_panel import PanelTestCase

PARCEL = {"weight": 750, "length": 20, "width": 15, "height": 10}


class FakeShiprocket:
    """Stands in for requests.request. Remembers orders the way the real one does."""

    def __init__(self):
        self.calls, self.orders, self.awbs, self.broken = [], {}, {}, {}
        self.rate, self.track = 62.5, {"track_status": 0}

    def count(self, path):
        return sum(call[0].startswith(path) for call in self.calls)

    def __call__(self, method, url, **options):
        path = url.removeprefix("https://apiv2.shiprocket.in/v1/external")
        self.calls.append((path, options.get("json") or options.get("params")))
        if path != "/auth/login" and not options["headers"]["Authorization"].startswith("Bearer "):
            raise AssertionError("no token")
        trouble = self.broken.get(path)
        if isinstance(trouble, tuple):
            return self.reply(*trouble)
        reply = self.answer(path, options.get("json"))
        if trouble == "answer lost":  # Shiprocket did the work, but we never hear about it
            raise requests.Timeout()
        return self.reply(200, reply)

    @staticmethod
    def reply(status, data):
        response = requests.Response()
        response.status_code = status
        response._content = data if isinstance(data, bytes) else requests.compat.json.dumps(data).encode()
        return response

    def answer(self, path, sent):
        if path == "/auth/login":
            return {"token": "abc"}
        if path == "/settings/company/pickup":
            return {"data": {"shipping_address": [
                {"pickup_location": "Old", "pin_code": "400001", "is_primary_location": 0},
                {"pickup_location": "Shop", "pin_code": "395001", "is_primary_location": 1}]}}
        if path == "/courier/serviceability/":
            return {"status": 200, "data": {"recommended_courier_company_id": 10, "available_courier_companies": [
                {"courier_company_id": 24, "courier_name": "Air Fast", "rate": 120, "estimated_delivery_days": "2", "blocked": 0},
                {"courier_company_id": 10, "courier_name": "Delhivery Surface", "rate": self.rate, "estimated_delivery_days": "4", "blocked": 0},
                {"courier_company_id": 11, "courier_name": "No rate", "rate": "N/A", "blocked": 0},
                {"courier_company_id": 12, "courier_name": "Blocked", "rate": 1, "blocked": 1}]}}
        if path == "/orders/create/adhoc":
            number = self.orders.setdefault(sent["order_id"], 500 + len(self.orders))
            return {"order_id": number, "shipment_id": number + 1000, "status": "NEW", "awb_code": None}
        if path.startswith("/shipments/"):
            return {"data": {"awb": self.awbs.get(int(path.split("/")[-1])), "courier": "Delhivery Surface"}}
        if path == "/courier/assign/awb":
            self.awbs[sent["shipment_id"]] = f"AWB{sent['shipment_id']}"
            return {"awb_assign_status": 1, "response": {"data": {"awb_code": f"AWB{sent['shipment_id']}", "courier_name": "Delhivery Surface"}}}
        if path == "/courier/generate/pickup":
            return {"pickup_status": 1, "response": {"pickup_scheduled_date": "2027-01-02 14:00:00"}}
        if path == "/courier/generate/label":
            return {"label_created": 1, "label_url": "https://files.example/label.pdf", "not_created": []}
        if path == "/orders/cancel":
            return {"message": "Order cancelled successfully.", "status_code": 200}
        if path.startswith("/courier/track/awb/"):
            return {"tracking_data": self.track}
        raise AssertionError(path)


class CourierTestCase(PanelTestCase):
    def book(self, order, courier="10", price="62.50", **changes):
        return self.press(order, "book", courier=courier, price=price, **{**PARCEL, **changes})

    def press(self, order, action, **data):
        with self.captureOnCommitCallbacks(execute=True):
            reply = self.client.post(f"/manage/orders/{order.number}/courier/", {"action": action, **data}, follow=True)
        order.refresh_from_db()
        return reply


@override_settings(SHIPROCKET_EMAIL="api@test.in", SHIPROCKET_PASSWORD="pw", SHIPROCKET_PICKUP_LOCATION="", SHIPROCKET_WEBHOOK_TOKEN="long-token")
class ShiprocketTests(CourierTestCase):
    def setUp(self):
        super().setUp()
        self.ship = FakeShiprocket()
        patcher = patch("shipping.couriers.requests.request", self.ship)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hear(self, awb, status, date=None, token="long-token", **extra):
        scans = [{"date": date, "sr-status": status}] if date else []
        self.client.logout()
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.post("/api/parcels/updates/", {"awb": awb, "shipment_status_id": status, "shipment_status": "X", "scans": scans, **extra}, format="json",
                                    headers={"X-Api-Key": token} if token else {})

    def booked(self):
        order = self.paid_order()
        self.book(order)
        return order, Shipment.objects.get(order=order)

    # --- Booking ---
    def test_prices_then_booking(self):
        order = self.paid_order(2)
        page = self.client.get(f"/manage/orders/{order.number}/", PARCEL)
        self.assertEqual([(o.name, str(o.price), o.recommended) for o in page.context["offers"]], [("Delhivery Surface", "62.50", True), ("Air Fast", "120.00", False)])
        asked = dict(self.ship.calls)["/courier/serviceability/"]
        self.assertEqual((asked["pickup_postcode"], asked["delivery_postcode"], asked["weight"], asked["cod"]), ("395001", "395007", 0.75, 0))
        self.assertEqual(Shipment.objects.count(), 0)  # looking is free

        self.assertContains(self.book(order), "will collect the parcel")
        shipment = order.shipments.get()
        self.assertEqual((order.status, order.courier, order.tracking_number), ("paid", "Delhivery Surface", "AWB1500"))
        self.assertEqual((shipment.state, str(shipment.cost), shipment.pickup_booked), ("booked", "62.50", True))
        sent = dict(self.ship.calls)["/orders/create/adhoc"]
        self.assertEqual((sent["order_id"], sent["sub_total"], sent["billing_phone"], sent["pickup_location"], sent["payment_method"]),
                         (f"{order.number}-1", "999.00", "9876543210", "Shop", "Prepaid"))
        self.assertEqual(sent["order_items"], [{"name": "Blue lamp", "sku": f"P{self.lamp.pk}", "units": 2, "selling_price": "499.50"}])
        self.assertEqual(self.ship.count("/auth/login"), 1)  # signed in once, then reused

    def test_booking_again_never_pays_twice(self):
        order, _ = self.booked()
        self.assertContains(self.book(order), "already booked")
        self.assertEqual(self.ship.count("/courier/assign/awb"), 1)
        self.assertEqual(Shipment.objects.count(), 1)

    def test_a_lost_answer_continues_the_same_booking(self):
        for path in ["/orders/create/adhoc", "/courier/assign/awb"]:
            with self.subTest(path):
                self.ship.calls.clear()
                Shipment.objects.all().delete()
                Order.objects.all().update(status="cancelled")
                Product.objects.update(stock=5)
                self.as_user(self.customer)
                self.add_to_cart(self.lamp)
                number = self.checkout(path).data["number"]
                Order.objects.filter(number=number).update(status="paid")
                order = Order.objects.get(number=number)
                self.sign_in(self.admin)

                self.ship.broken[path] = "answer lost"
                before = len(self.ship.orders)
                self.assertContains(self.book(order), "didn&#x27;t answer")
                self.assertEqual(order.shipments.get().state, "booking")
                self.assertContains(self.client.get(f"/manage/orders/{number}/"), "This booking didn't finish")
                self.ship.broken.clear()
                self.book(order)
                self.assertEqual(order.shipments.get().state, "booked")
                self.assertEqual(len(self.ship.orders), before + 1)
                self.assertEqual(self.ship.count("/courier/assign/awb"), 1)  # paid once

    def test_a_changed_price_is_not_booked(self):
        order = self.paid_order()
        self.ship.rate = 90
        self.assertContains(self.book(order), "now costs ₹90.00")
        self.assertEqual((self.ship.count("/orders/create"), Shipment.objects.count()), (0, 0))

    def test_low_balance_and_refusals_are_explained(self):
        order = self.paid_order()
        self.ship.broken["/orders/create/adhoc"] = (422, {"message": "Invalid.", "errors": {"billing_city": ["City is wrong."]}})
        self.assertContains(self.book(order), "City is wrong.")
        self.assertEqual(Shipment.objects.count(), 0)  # nothing exists, so the parcel can be changed
        self.ship.broken = {"/courier/assign/awb": (200, {"awb_assign_status": 0, "status_code": 350, "message": "Recharge"})}
        self.assertContains(self.book(order), "balance is too low")
        self.assertEqual((order.courier, order.shipments.get().state), ("", "booking"))
        self.ship.broken = {}
        self.book(order)
        self.assertEqual(order.courier, "Delhivery Surface")

    def test_wrong_password_and_expired_token(self):
        order = self.paid_order()
        self.ship.broken["/auth/login"] = (400, {"message": "Invalid email and password combination"})
        self.assertContains(self.client.get(f"/manage/orders/{order.number}/", PARCEL), "accept the email and password")
        self.ship.broken = {"/settings/company/pickup": (401, {"message": "Token has expired"})}
        self.ship.calls.clear()
        self.assertContains(self.client.get(f"/manage/orders/{order.number}/", PARCEL), "Token has expired")
        self.assertEqual(self.ship.count("/auth/login"), 2)  # tried once more, then stopped

    def test_unreadable_answers_do_not_crash(self):
        order = self.paid_order()
        for answer in [(500, b"<html>"), (200, b"<html>"), (429, b""), (200, [])]:
            self.ship.broken["/courier/serviceability/"] = answer
            self.assertContains(self.client.get(f"/manage/orders/{order.number}/", PARCEL), "didn&#x27;t answer")

    def test_a_failed_pickup_is_retried_alone(self):
        order = self.paid_order()
        self.ship.broken["/courier/generate/pickup"] = (400, {"message": "Try later"})
        self.assertContains(self.book(order), "No pickup yet")
        self.assertEqual(order.tracking_number, "AWB1500")
        self.ship.broken["/courier/generate/pickup"] = (400, {"message": "Already in Pickup Queue."})
        self.press(order, "pickup")
        self.assertTrue(order.shipments.get().pickup_booked)
        self.assertEqual(self.ship.count("/courier/assign/awb"), 1)

    def test_what_cannot_be_booked(self):
        order = self.paid_order()
        for changes, words in [({"total": 50000}, "e-way bill"), ({"address": "a" * 191}, "too long"), ({"status": "shipped"}, "Only a paid order")]:
            old = {name: getattr(order, name) for name in changes}
            Order.objects.filter(pk=order.pk).update(**changes)
            self.assertContains(self.book(order), words)
            Order.objects.filter(pk=order.pk).update(**old)
        self.assertContains(self.book(order, weight="0"), "Check the weight")
        self.assertContains(self.book(order, price="x"), "Check the weight")
        self.assertEqual(self.ship.count("/orders/create"), 0)

    def test_a_wrong_phone_number_is_noticed(self):
        order = self.paid_order()
        for phone, ok in [("+91 23456487232", False), ("12345", False), ("+91 98765 43210", True), ("098765-43210", True)]:
            Order.objects.filter(pk=order.pk).update(phone=phone)
            page = self.client.get(f"/manage/orders/{order.number}/", PARCEL)
            self.assertEqual(bool(page.context["offers"]), ok, phone)
        self.as_user(self.customer)
        self.add_to_cart(self.lamp)
        for phone in ["+91 23456487232", "1234567890", "98765 4321"]:
            self.assertEqual(self.checkout(phone, phone=phone).status_code, 400)
        self.assertEqual(self.checkout("good", phone="+91 98765 43210").status_code, 201)

    def test_only_one_request_at_a_time(self):
        order, shipment = self.booked()
        Shipment.objects.update(busy_until=timezone.now() + timedelta(minutes=1))
        self.assertContains(self.press(order, "cancel"), "being handled right now")
        Shipment.objects.update(busy_until=timezone.now() - timedelta(minutes=1))  # a server that stopped halfway
        self.press(order, "cancel")
        self.assertEqual(Shipment.objects.get().state, "cancelled")

    # --- Labels and cancelling ---
    def test_official_labels(self):
        order, _ = self.booked()
        reply = self.client.get(f"/manage/print/courier-labels/?order={order.number}")
        self.assertRedirects(reply, "https://files.example/label.pdf", fetch_redirect_response=False)
        self.assertRedirects(self.client.get(f"/manage/print/labels/?order={order.number}"), "/manage/orders/")  # not our own label
        for bad in ["javascript:alert(1)", "", None]:
            self.ship.broken["/courier/generate/label"] = (200, {"label_created": 1, "label_url": bad})
            self.assertRedirects(self.client.get(f"/manage/print/courier-labels/?order={order.number}"), f"/manage/orders/{order.number}/")

    def test_cancel_and_book_again(self):
        order, shipment = self.booked()
        with self.assertRaises(order_services.Conflict):
            order_services.cancel_order(order)  # neither the owner nor the customer can forget the courier
        self.assertContains(self.act(order, "ship", courier="Other", tracking_number="1"), "already booked")
        self.ship.broken["/orders/cancel"] = (400, {"message": "Cannot cancel order when shipment status is Picked"})
        self.assertContains(self.press(order, "cancel"), "Cannot cancel order")
        self.assertEqual(order.tracking_number, "AWB1500")
        self.ship.broken = {}
        self.press(order, "cancel")
        self.assertEqual((order.status, order.courier, order.tracking_number, order.tracking_url), ("paid", "", "", ""))
        self.book(order)
        self.assertEqual(order.shipments.first().reference, f"{order.number}-2")  # a new name: the old one stays cancelled
        self.press(order, "cancel")
        order_services.cancel_order(order)

    # --- Updates from the courier ---
    def test_updates_move_the_order_forward_once(self):
        order, shipment = self.booked()
        mail.outbox.clear()
        for status, date, expected in [
            (3, None, "paid"), (42, "2027-01-02 15:00:00", "shipped"), (42, "2027-01-02 15:00:00", "shipped"),
            (17, "2027-01-04 09:00:00", "shipped"), (18, "2027-01-03 09:00:00", "shipped"), (7, "2027-01-04 12:00:00", "delivered"),
            (18, "2027-01-05 09:00:00", "delivered"),
        ]:
            self.assertEqual(self.hear(shipment.awb, status, date).status_code, 200)
            order.refresh_from_db()
            self.assertEqual(order.status, expected, status)
            if status == 18:
                shipment.refresh_from_db()
                self.assertNotEqual(shipment.status_id, 18)  # older, or after the end
        self.assertEqual(len([m for m in mail.outbox if "on its way" in m.subject]), 1)
        self.assertIn("https://shiprocket.co/tracking/AWB1500", mail.outbox[0].body)

    def test_updates_need_the_token_and_survive_nonsense(self):
        order, shipment = self.booked()
        for token in ["", "wrong", "é"]:
            self.assertEqual(self.hear(shipment.awb, 7, "2027-01-04 12:00:00", token=token).status_code, 401)
        with override_settings(SHIPROCKET_WEBHOOK_TOKEN=""):
            self.assertEqual(self.hear(shipment.awb, 7, token="").status_code, 401)
        for awb, status in [("123456", 7), ("", 7), (None, None), (shipment.awb, "abc"), (shipment.awb, -1), (shipment.awb, 10**9)]:
            self.assertEqual(self.client.post("/api/parcels/updates/", {"awb": awb, "shipment_status_id": status, "scans": ["x"]}, format="json", headers={"X-Api-Key": "long-token"}).status_code, 200)
        self.assertEqual(self.client.post("/api/parcels/updates/", [1], format="json", headers={"X-Api-Key": "long-token"}).status_code, 200)
        order.refresh_from_db()
        self.assertEqual(order.status, "paid")

    def test_problems_are_shown_to_the_owner(self):
        order, shipment = self.booked()
        self.hear(shipment.awb, 42, "2027-01-02 15:00:00")
        self.hear(shipment.awb, 21, "2027-01-03 15:00:00")
        self.sign_in(self.admin)
        self.assertContains(self.client.get("/manage/"), "1 parcel with a courier problem")
        self.assertContains(self.client.get("/manage/orders/?status=problem"), order.number)
        self.assertContains(self.client.get(f"/manage/orders/{order.number}/"), "Delivery attempt failed")

    def test_cancelled_by_the_courier(self):
        order, shipment = self.booked()
        self.hear(shipment.awb, 8)
        order.refresh_from_db()
        shipment.refresh_from_db()
        self.assertEqual((order.status, order.courier, shipment.state), ("paid", "", "cancelled"))

    def test_missed_updates_are_found(self):
        order, shipment = self.booked()
        call_command("update_tracking", stdout=StringIO())
        self.assertEqual(services.check_all_tracking(), 0)  # asked just now
        Shipment.objects.update(checked_at=timezone.now() - timedelta(hours=4))
        self.ship.track = {"track_status": 1, "shipment_status": 7, "shipment_track": [{"current_status": "Delivered"}],
                           "shipment_track_activities": [{"date": "2027-01-04 11:37:00", "sr-status": "7"}, {"date": None, "sr-status": "NA"}]}
        self.assertEqual(services.check_all_tracking(), 1)
        order.refresh_from_db()
        self.assertEqual(order.status, "delivered")

    # --- Who may do what ---
    def test_only_admins_can_book_or_print(self):
        order = self.paid_order()
        for user in [self.customer, self.seller]:
            self.sign_in(user)
            self.assertEqual(self.client.post(f"/manage/orders/{order.number}/courier/", {"action": "book", **PARCEL}).status_code, 403)
            self.assertEqual(self.client.get(f"/manage/print/courier-labels/?order={order.number}").status_code, 403)
        self.assertEqual(self.ship.calls, [])


@override_settings(SHIPROCKET_EMAIL="", SHIPROCKET_PASSWORD="", ALLOW_TEST_COURIER=True)
class PracticeCourierTests(CourierTestCase):
    def test_the_whole_journey_without_an_account(self):
        Product.objects.filter(pk=self.lamp.pk).update(packed_weight=300, packed_length=20, packed_width=10, packed_height=5)
        order = self.paid_order(2)
        page = self.client.get(f"/manage/orders/{order.number}/")
        self.assertEqual(page.context["parcel_form"].initial, {"weight": 600, "length": 20, "width": 10, "height": 10})
        self.assertContains(self.client.get(f"/manage/orders/{order.number}/", PARCEL), "Practice Surface")
        self.book(order, courier="1", price="90")
        self.assertEqual(order.status, "paid")
        self.assertContains(self.client.get(f"/manage/print/labels/?order={order.number}"), order.tracking_number)
        for expected in ["shipped", "shipped", "delivered"]:
            self.press(order, "practice")
            self.assertEqual(order.status, expected)

    def test_not_available_on_a_live_server(self):
        order = self.paid_order()
        with override_settings(ALLOW_TEST_COURIER=False):
            self.assertNotContains(self.client.get(f"/manage/orders/{order.number}/"), "Book a courier")
            self.assertContains(self.book(order, courier="1", price="90"), "No courier service is connected")
            self.assertContains(self.act(order, "ship", courier="India Post", tracking_number="X"), "India Post")
        self.assertEqual(order.status, "shipped")

    def test_handing_over_by_hand(self):
        order = self.paid_order()
        self.book(order, courier="1", price="90")
        self.act(order, "handed")
        self.assertEqual(order.status, "shipped")
        self.assertIn("Practice Surface", mail.outbox[-1].body)
