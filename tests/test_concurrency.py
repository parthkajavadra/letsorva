"""
Real simultaneous requests, using threads. These need real row locks, so they run on
PostgreSQL and are skipped on SQLite. See "Tests" in the README.
"""
import time
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

from django.db import connection
from django.test import TransactionTestCase, override_settings, skipUnlessDBFeature
from rest_framework.test import APIClient

from billing.models import Document
from billing.services import make_invoice
from cart.models import CartItem
from catalog.models import Product
from orders.models import Order
from payments.models import Payment
from shipping.models import Shipment

from .helpers import ADDRESS, make_shop
from .test_billing import store
from .test_shipping import PARCEL, FakeShiprocket

THREADS = 8


@skipUnlessDBFeature("has_select_for_update")
@override_settings(ALLOW_TEST_GATEWAY=True, RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
class ConcurrencyTests(TransactionTestCase):
    def setUp(self):
        make_shop(self)

    def at_once(self, request):
        """Calls request(client, n) from many threads, released at the same moment."""
        barrier = Barrier(THREADS)

        def work(n):
            try:
                barrier.wait(timeout=10)
                return request(APIClient(), n)
            finally:
                connection.close()

        with ThreadPoolExecutor(THREADS) as pool:
            return list(pool.map(work, range(THREADS)))

    def post(self, client, user, url, data=None, **headers):
        client.force_authenticate(user)
        return client.post(url, data or {}, headers=headers)

    def test_same_key_at_the_same_moment_creates_one_order(self):
        CartItem.objects.create(user=self.customer, product=self.lamp, quantity=2)
        replies = self.at_once(lambda c, n: self.post(c, self.customer, "/api/orders/", ADDRESS, **{"Idempotency-Key": "same"}))
        self.assertEqual({r.status_code for r in replies}, {201})
        self.assertEqual(len({r.data["number"] for r in replies}), 1)
        self.assertEqual((Order.objects.count(), Product.objects.get(pk=self.lamp.pk).stock), (1, 3))

    def test_different_keys_at_the_same_moment_create_one_order(self):
        CartItem.objects.create(user=self.customer, product=self.lamp, quantity=1)
        replies = self.at_once(lambda c, n: self.post(c, self.customer, "/api/orders/", ADDRESS, **{"Idempotency-Key": f"k{n}"}))
        self.assertEqual(sorted(r.status_code for r in replies), [201] + [409] * (THREADS - 1))

    def test_last_items_are_never_oversold(self):
        from accounts.models import User
        buyers = [User.objects.create_user(f"b{n}@test.in", "x", name="B") for n in range(THREADS)]
        for buyer in buyers:
            CartItem.objects.create(user=buyer, product=self.rug, quantity=1)
        replies = self.at_once(lambda c, n: self.post(c, buyers[n], "/api/orders/", ADDRESS, **{"Idempotency-Key": "k"}))
        self.assertEqual(sum(r.status_code == 201 for r in replies), 2)  # two in stock
        self.assertEqual(Product.objects.get(pk=self.rug.pk).stock, 0)

    def test_paying_and_cancelling_at_the_same_moment_stay_consistent(self):
        client = APIClient()
        CartItem.objects.create(user=self.customer, product=self.lamp, quantity=1)
        number = self.post(client, self.customer, "/api/orders/", ADDRESS, **{"Idempotency-Key": "k"}).data["number"]
        url = f"/api/orders/{number}/"
        self.at_once(lambda c, n: self.post(c, self.customer, url + "pay/"))
        self.assertEqual(Payment.objects.count(), 1)
        # Whoever wins, the order ends up cancelled: the money is either never taken or due back.
        self.at_once(lambda c, n: self.post(c, self.customer, url + ("cancel/" if n % 2 else "pay/confirm/"), {"outcome": "success"}))
        outcome = (Order.objects.get().status, Payment.objects.get().status, Product.objects.get(pk=self.lamp.pk).stock)
        self.assertIn(outcome, [("cancelled", "refund_due", 5), ("cancelled", "created", 5)])

    @override_settings(MULTIPLE_SELLERS=False, SHIPROCKET_EMAIL="api@test.in", SHIPROCKET_PASSWORD="pw", SHIPROCKET_PICKUP_LOCATION="")
    def test_booking_a_courier_many_times_at_once_pays_once(self):
        order = Order.objects.create(user=self.customer, total=500, status=Order.Status.PAID, **ADDRESS)
        ship = FakeShiprocket()

        def slow(method, url, **options):
            time.sleep(0.05)
            return ship(method, url, **options)

        def press(client, n):
            client.force_login(self.admin)
            if n == 0:  # and a customer who cancels at the same moment
                client.force_login(self.customer)
                return client.post(f"/api/orders/{order.number}/cancel/").status_code
            return client.post(f"/manage/orders/{order.number}/courier/", {"action": "book", "courier": "10", "price": "62.50", **PARCEL}).status_code

        with patch("shipping.couriers.requests.request", slow):
            results = self.at_once(press)
        self.assertNotIn(500, results)
        order.refresh_from_db()
        # Either the courier was booked once, or the customer cancelled first. Never both.
        booked = Shipment.objects.filter(state="booked").count()
        self.assertEqual(ship.count("/courier/assign/awb"), booked)
        self.assertEqual((booked, order.status), (1, "paid") if booked else (0, "cancelled"))

    @override_settings(MULTIPLE_SELLERS=False)
    def test_invoice_numbers_made_at_once_have_no_gaps(self):
        orders = [Order.objects.create(user=self.customer, total=500, status=Order.Status.PAID, **ADDRESS) for _ in range(THREADS // 2)]
        with store(gstin=""):
            made = self.at_once(lambda client, n: make_invoice(orders[n // 2]).number)  # two threads per order
        self.assertEqual(sorted(number[-5:] for number in set(made)), [f"{n:05}" for n in range(1, THREADS // 2 + 1)])
        self.assertEqual(Document.objects.count(), THREADS // 2)
