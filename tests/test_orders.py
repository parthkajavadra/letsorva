from datetime import timedelta

from django.utils import timezone

from catalog.models import Product
from orders.models import IdempotencyKey, Order
from orders.services import expire_unpaid_orders

from .helpers import ShopTestCase


class CartTests(ShopTestCase):
    def test_adding_twice_increases_the_quantity(self):
        self.as_user(self.customer)
        self.add_to_cart(self.lamp, 1)
        cart = self.add_to_cart(self.lamp, 2).data
        self.assertEqual((len(cart["items"]), cart["count"], cart["total"]), (1, 3, "1498.50"))

    def test_cannot_add_more_than_the_stock(self):
        self.as_user(self.customer)
        self.assertEqual(self.add_to_cart(self.lamp, 6).status_code, 409)

    def test_a_cart_is_private(self):
        self.as_user(self.customer)
        item = self.add_to_cart(self.lamp).data["items"][0]["id"]
        self.as_user(self.stranger)
        self.assertEqual(self.client.get("/api/cart/").data["items"], [])
        self.assertEqual(self.client.patch(f"/api/cart/items/{item}/", {"quantity": 2}).status_code, 404)
        self.assertEqual(self.client.delete(f"/api/cart/items/{item}/").status_code, 404)


class CheckoutTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.as_user(self.customer)

    def test_checkout_creates_an_order_reserves_stock_and_empties_the_cart(self):
        self.add_to_cart(self.lamp, 2)
        self.add_to_cart(self.rug, 1)
        response = self.checkout()
        self.assertEqual(response.status_code, 201)
        self.assertEqual((response.data["status"], response.data["total"]), ("pending", "1999.00"))
        self.assertEqual((self.stock(self.lamp), self.stock(self.rug)), (3, 1))
        self.assertEqual(self.client.get("/api/cart/").data["count"], 0)

    def test_same_key_returns_the_same_order(self):
        self.add_to_cart(self.lamp, 2)
        first, second = self.checkout("abc"), self.checkout("abc")
        self.assertEqual((first.headers["Idempotent-Replayed"], second.headers["Idempotent-Replayed"]), ("false", "true"))
        self.assertEqual(first.json(), second.json())
        self.assertEqual((Order.objects.count(), self.stock(self.lamp)), (1, 3))

    def test_same_key_with_different_details_is_refused(self):
        self.add_to_cart(self.lamp)
        self.checkout("abc")
        self.assertEqual(self.checkout("abc", city="Pune").status_code, 422)

    def test_keys_belong_to_one_user(self):
        self.add_to_cart(self.lamp)
        first = self.checkout("abc").data["number"]
        self.as_user(self.stranger)
        self.add_to_cart(self.lamp)
        self.assertNotEqual(self.checkout("abc").data["number"], first)

    def test_key_is_required(self):
        self.add_to_cart(self.lamp)
        self.assertEqual(self.checkout("").status_code, 400)

    def test_failed_checkout_changes_nothing_and_can_be_retried_with_the_same_key(self):
        self.add_to_cart(self.lamp, 1)
        self.add_to_cart(self.rug, 2)
        Product.objects.filter(pk=self.rug.pk).update(stock=1)  # someone else bought one
        self.assertEqual(self.checkout("abc").status_code, 409)
        self.assertEqual((Order.objects.count(), IdempotencyKey.objects.count(), self.stock(self.lamp)), (0, 0, 5))
        self.assertEqual(self.client.get("/api/cart/").data["count"], 3)

        Product.objects.filter(pk=self.rug.pk).update(stock=2)
        self.assertEqual(self.checkout("abc").status_code, 201)

    def test_customer_is_told_when_a_price_changed(self):
        self.add_to_cart(self.lamp)
        Product.objects.filter(pk=self.lamp.pk).update(price=600)
        self.assertEqual(self.checkout(expected_total="499.50").status_code, 409)
        self.assertEqual(self.checkout(expected_total="600.00").status_code, 201)

    def test_past_orders_keep_their_details_when_a_product_is_deleted(self):
        number = self.make_order()
        self.lamp.delete()
        item = self.client.get(f"/api/orders/{number}/").data["items"][0]
        self.assertEqual((item["product_name"], item["unit_price"]), ("Blue lamp", "499.50"))
        self.assertEqual(self.client.post(f"/api/orders/{number}/cancel/").status_code, 200)

    def test_orders_are_private(self):
        number = self.make_order()
        self.as_user(self.stranger)
        self.assertEqual(self.client.get("/api/orders/").data["count"], 0)
        for method, path in [("get", ""), ("post", "cancel/"), ("post", "pay/"), ("post", "pay/confirm/")]:
            self.assertEqual(getattr(self.client, method)(f"/api/orders/{number}/{path}").status_code, 404)

    def test_cancelling_twice_restocks_once(self):
        number = self.make_order(quantity=2)
        for _ in range(2):
            self.assertEqual(self.client.post(f"/api/orders/{number}/cancel/").data["status"], "cancelled")
        self.assertEqual(self.stock(self.lamp), 5)

    def test_only_old_unpaid_orders_expire(self):
        number = self.make_order(quantity=2)
        self.assertEqual(expire_unpaid_orders(), 0)
        Order.objects.filter(number=number).update(created_at=timezone.now() - timedelta(hours=1))
        self.assertEqual(expire_unpaid_orders(), 1)
        self.assertEqual(self.stock(self.lamp), 5)
