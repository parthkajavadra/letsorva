import shutil
import tempfile
from decimal import Decimal

from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APITestCase

from accounts.models import User
from catalog.models import Category, Product

PASSWORD = "correct-horse-42"
ADDRESS = {
    "full_name": "Meera Shah", "phone": "9876543210", "address": "12 MG Road",
    "city": "Surat", "state": "Gujarat", "pincode": "395007",
}


def make_shop(test):
    """Two sellers, two customers, one admin and two products."""
    test.seller = User.objects.create_user("seller@test.in", PASSWORD, name="Seller", role="seller", seller_approved=True)
    test.other_seller = User.objects.create_user("other@test.in", PASSWORD, name="Other", role="seller", seller_approved=True)
    test.customer = User.objects.create_user("customer@test.in", PASSWORD, name="Customer")
    test.stranger = User.objects.create_user("stranger@test.in", PASSWORD, name="Stranger")
    test.admin = User.objects.create_superuser("admin@test.in", PASSWORD, name="Admin")
    test.category = Category.objects.create(name="Home", slug="home")
    test.lamp = Product.objects.create(seller=test.seller, category=test.category, name="Blue lamp", price="499.50", stock=5)
    test.rug = Product.objects.create(seller=test.other_seller, category=test.category, name="Red rug", price="1000", stock=2)


# Delivery is free here so totals are easy to read; test_launch.py covers the charges.
# Several sellers, which has the most rules; test_panel.py covers the single shop.
@override_settings(SHIPPING_FEE=Decimal(0), MULTIPLE_SELLERS=True)
class ShopTestCase(APITestCase):
    def setUp(self):
        cache.clear()  # resets the login rate limit
        make_shop(self)
        media = tempfile.mkdtemp()  # uploads from tests never reach the real media folder
        self.addCleanup(shutil.rmtree, media)
        override = override_settings(MEDIA_ROOT=media)
        override.enable()
        self.addCleanup(override.disable)

    def as_user(self, user):
        self.client.force_authenticate(user)

    def add_to_cart(self, product, quantity=1):
        return self.client.post("/api/cart/items/", {"product": product.pk, "quantity": quantity})

    def checkout(self, key="key-1", **changes):
        return self.client.post("/api/orders/", {**ADDRESS, **changes}, headers={"Idempotency-Key": key})

    def make_order(self, quantity=1):
        self.as_user(self.customer)
        self.add_to_cart(self.lamp, quantity)
        return self.checkout().data["number"]

    def stock(self, product):
        return Product.objects.get(pk=product.pk).stock
