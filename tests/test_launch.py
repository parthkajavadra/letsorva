"""Seller approval, delivery charges, emails, password reset, photos and returns."""
import re
from decimal import Decimal
from io import BytesIO

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from PIL import Image

from accounts.models import User
from catalog.models import Product
from orders import services
from orders.models import Order

from web.templatetags.money import rupees

from .helpers import PASSWORD, ShopTestCase


class SellerApprovalTests(ShopTestCase):
    def test_new_sellers_wait_for_approval(self):
        self.client.post("/api/auth/register/", {"email": "n@test.in", "name": "N", "password": PASSWORD, "role": "seller", "seller_approved": True})
        seller = User.objects.get(email="n@test.in")
        self.assertFalse(seller.seller_approved)
        product = {"name": "Vase", "price": "250", "stock": 3, "category": self.category.pk}
        self.as_user(seller)
        self.assertEqual(self.client.post("/api/products/", product).status_code, 403)
        User.objects.filter(pk=seller.pk).update(seller_approved=True)
        self.as_user(User.objects.get(pk=seller.pk))
        self.assertEqual(self.client.post("/api/products/", product).status_code, 201)

    def test_suspending_a_seller_takes_their_products_off_sale(self):
        self.as_user(self.customer)
        self.add_to_cart(self.lamp)
        User.objects.filter(pk=self.seller.pk).update(seller_approved=False)
        self.assertEqual([p["name"] for p in self.client.get("/api/products/").data["results"]], ["Red rug"])
        self.assertEqual(self.client.get(f"/api/products/{self.lamp.slug}/").status_code, 404)
        self.assertEqual(self.client.get("/api/cart/").data["items"][0]["problem"], "No longer available")
        self.assertEqual(self.checkout().status_code, 409)


@override_settings(SHIPPING_FEE=Decimal(79), FREE_SHIPPING_FROM=Decimal(999))
class DeliveryTests(ShopTestCase):
    def test_flat_fee_until_the_free_delivery_amount(self):
        self.as_user(self.customer)
        self.assertEqual(self.client.get("/api/cart/").data["total"], "0.00")
        cart = self.add_to_cart(self.lamp, 1).data
        self.assertEqual((cart["subtotal"], cart["shipping"], cart["total"]), ("499.50", "79.00", "578.50"))
        cart = self.add_to_cart(self.lamp, 1).data  # exactly 999
        self.assertEqual((cart["shipping"], cart["total"]), ("0.00", "999.00"))

    def test_the_order_is_charged_what_the_cart_showed(self):
        self.as_user(self.customer)
        shown = self.add_to_cart(self.lamp).data["total"]
        order = self.checkout(expected_total=shown).data
        self.assertEqual((order["subtotal"], order["shipping"], order["total"]), ("499.50", "79.00", shown))


@override_settings(ALLOW_TEST_GATEWAY=True, RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
class OrderEmailTests(ShopTestCase):
    def pay(self):
        self.url = f"/api/orders/{self.make_order()}/"
        self.client.post(self.url + "pay/")
        with self.captureOnCommitCallbacks(execute=True):
            for _ in range(2):
                self.client.post(self.url + "pay/confirm/", {"outcome": "success"})
        return Order.objects.get()

    def test_customer_seller_and_admin_get_one_email_each(self):
        User.objects.create_user("helper@test.in", "helper-pass-42", name="Helper", is_staff=True)  # may not see orders
        order = self.pay()
        self.assertEqual([m.to for m in mail.outbox], [["customer@test.in"], ["seller@test.in"], ["admin@test.in"]])
        self.assertIn(f"/manage/orders/{order.number}/", mail.outbox[2].body)
        self.assertIn(order.number, mail.outbox[0].body)
        self.assertNotIn("MG Road", mail.outbox[1].body)

    def test_admin_home_counts_orders_waiting_to_ship(self):
        order = self.pay()
        self.client.force_authenticate(None)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/admin/"), "New orders to ship: 1")
        services.advance_order(order, "shipped")
        self.assertContains(self.client.get("/admin/"), "No new orders to ship")

    @override_settings(EMAIL_BACKEND="does.not.Exist")
    def test_a_broken_mail_server_does_not_break_the_payment(self):
        with self.assertLogs("orders.emails", "ERROR"):
            self.assertEqual(self.pay().status, "paid")

    def test_shipping_email_has_the_tracking_number(self):
        order = self.pay()
        order.courier, order.tracking_number = "Delhivery", "DL123"
        order.save()
        with self.captureOnCommitCallbacks(execute=True):
            services.advance_order(order, "shipped")
        self.assertIn("shipped with Delhivery. Tracking number: DL123.", mail.outbox[-1].body)

    def test_returned_order_is_due_a_refund_but_not_restocked(self):
        order = self.pay()
        services.advance_order(order, "shipped")
        services.return_order(order)
        reply = self.client.get(self.url).data
        self.assertEqual((reply["status"], reply["refund"], self.stock(self.lamp)), ("returned", "due", 4))


class PasswordResetTests(ShopTestCase):
    def ask(self, email):
        return self.client.post("/api/auth/password-reset/", {"email": email})

    def test_the_emailed_link_changes_the_password_once(self):
        self.assertEqual(self.ask("Customer@test.in").status_code, 204)
        link = re.search(r"http://127.0.0.1:8000(/reset-password/\S+)", mail.outbox[0].body)[1]
        form = self.client.get(link, follow=True)
        url = form.redirect_chain[-1][0]
        reply = self.client.post(url, {"new_password1": "brand-new-pass-9", "new_password2": "brand-new-pass-9"})
        self.assertRedirects(reply, "/login/?reset=1")
        self.customer.refresh_from_db()
        self.assertTrue(self.customer.check_password("brand-new-pass-9"))
        self.assertContains(self.client.get(link, follow=True), "no longer works")

    def test_unknown_email_gets_the_same_answer_and_requests_are_limited(self):
        self.assertEqual(self.ask("nobody@test.in").status_code, 204)
        self.assertEqual(len(mail.outbox), 0)
        self.assertEqual([self.ask("nobody@test.in").status_code for _ in range(5)][-1], 429)


class PhotoTests(ShopTestCase):
    def upload(self, name, content):
        self.as_user(self.seller)
        return self.client.patch(f"/api/products/{self.lamp.slug}/", {"image": SimpleUploadedFile(name, content)}, format="multipart")

    def test_photos_are_shrunk_and_lose_their_location_data(self):
        photo, buffer = Image.new("RGB", (3000, 2000), "orange"), BytesIO()
        exif = photo.getexif()
        exif[0x010F] = "SecretPhone"
        photo.save(buffer, "JPEG", exif=exif)
        self.assertEqual(self.upload("me.jpg", buffer.getvalue()).status_code, 200)
        saved = Product.objects.get(pk=self.lamp.pk).image
        result = Image.open(saved)
        self.assertEqual((result.format, result.size, len(result.getexif())), ("WEBP", (1200, 800), 0))
        self.assertNotIn("me", saved.name)

    def test_files_that_are_not_photos_are_refused(self):
        self.assertEqual(self.upload("x.png", b"<script>alert(1)</script>").status_code, 400)


class MoneyFormatTests(ShopTestCase):
    def test_indian_grouping(self):
        for amount, expected in [("5", "₹5"), ("999.5", "₹999.50"), ("1000", "₹1,000"), ("1234567.25", "₹12,34,567.25")]:
            self.assertEqual(rupees(Decimal(amount)), expected)
