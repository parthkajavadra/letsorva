"""The owner's panel, help requests, and the shop with a single owner."""
from datetime import timedelta
from decimal import Decimal

from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone

from accounts.models import User
from catalog.models import Category, Product
from orders import services
from orders.models import Order
from payments.models import Payment
from support.models import HelpRequest

from .helpers import PASSWORD, ShopTestCase


@override_settings(MULTIPLE_SELLERS=False, ALLOW_TEST_GATEWAY=True, RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
class PanelTestCase(ShopTestCase):
    def paid_order(self, quantity=1):
        number = self.make_order(quantity)
        self.client.post(f"/api/orders/{number}/pay/")
        self.client.post(f"/api/orders/{number}/pay/confirm/", {"outcome": "success"})
        self.sign_in(self.admin)
        return Order.objects.get(number=number)

    def sign_in(self, user):
        self.client.force_authenticate(None)
        self.client.force_login(user)

    def act(self, order, action, **data):
        with self.captureOnCommitCallbacks(execute=True):
            reply = self.client.post(f"/manage/orders/{order.number}/action/", {"action": action, **data}, follow=True)
        order.refresh_from_db()
        return reply


class SingleShopTests(PanelTestCase):
    def test_nobody_else_can_become_a_seller(self):
        data = {"email": "new@test.in", "name": "New", "password": "a-long-pass-77", "role": "seller"}
        self.assertEqual(self.client.post("/api/auth/register/", data).status_code, 400)
        self.as_user(self.seller)
        product = {"name": "Vase", "price": "250", "stock": 3, "category": self.category.pk}
        self.assertEqual(self.client.post("/api/products/", product).status_code, 403)
        self.assertEqual(self.client.patch(f"/api/products/{self.lamp.slug}/", {"price": "1"}).status_code, 403)
        self.assertEqual(self.client.get("/api/orders/sales/").status_code, 403)
        self.sign_in(self.seller)
        self.assertEqual(self.client.get("/seller/").status_code, 404)
        self.assertNotContains(self.client.get("/"), "Sell on Letsorva")

    def test_only_the_admin_is_told_about_a_new_order(self):
        with self.captureOnCommitCallbacks(execute=True):
            self.paid_order()
        self.assertEqual([m.to[0] for m in mail.outbox], ["customer@test.in", "admin@test.in"])

    def test_the_owners_products_stay_visible_if_other_sellers_are_allowed_later(self):
        Product.objects.create(seller=self.admin, category=self.category, name="Own vase", price=100, stock=1)
        with override_settings(MULTIPLE_SELLERS=True):
            self.assertContains(self.client.get("/api/products/"), "Own vase")


class PanelAccessTests(PanelTestCase):
    def test_only_admins_with_permission_get_in(self):
        order = self.paid_order()
        complaint = HelpRequest.objects.create(order=order, reason="other")
        pages = ["", "orders/", f"orders/{order.number}/", f"print/labels/?order={order.number}", f"print/slips/?order={order.number}",
                 "products/", "products/new/", f"products/{self.lamp.pk}/", "categories/", f"categories/{self.category.pk}/",
                 "complaints/", f"complaints/{complaint.pk}/", "reports/", "reports/download/"]
        helper = User.objects.create_user("helper@test.in", PASSWORD, name="Helper", is_staff=True)
        for user, expected in [(self.admin, 200), (self.customer, 403), (self.seller, 403), (helper, 403)]:
            self.sign_in(user)
            for page in pages:
                self.assertEqual(self.client.get("/manage/" + page).status_code, expected, (user, page))
        self.client.logout()
        for page in pages:
            self.assertIn("/login/?next=/manage/", self.client.get("/manage/" + page)["Location"])

    def test_buttons_are_protected_too(self):
        order = self.paid_order()
        self.sign_in(self.customer)
        urls = [f"orders/{order.number}/action/", f"orders/{order.number}/refund/", f"products/{self.lamp.pk}/delete/"]
        for url in urls:
            self.assertEqual(self.client.post("/manage/" + url, {"action": "cancel"}).status_code, 403)
        self.sign_in(self.admin)
        for url in urls:
            self.assertEqual(self.client.get("/manage/" + url).status_code, 405)


class PanelOrderTests(PanelTestCase):
    def test_ship_deliver_return_and_refund(self):
        order = self.paid_order()
        self.assertContains(self.client.get("/manage/orders/?status=paid"), order.number)
        self.act(order, "ship", courier="", tracking_number="X1")
        self.assertEqual(order.status, "paid")
        self.act(order, "ship", courier="Delhivery", tracking_number="DL1")
        self.assertEqual((order.status, order.courier, order.tracking_number), ("shipped", "Delhivery", "DL1"))
        self.assertIn("Tracking number: DL1", mail.outbox[-1].body)
        self.act(order, "tracking", courier="Delhivery", tracking_number="DL2")
        self.assertEqual(order.tracking_number, "DL2")
        self.act(order, "deliver")
        self.act(order, "return")
        self.assertEqual((order.status, order.payment.status), ("returned", "refund_due"))
        self.assertContains(self.client.get("/manage/orders/?status=refund_due"), order.number)
        for _ in range(2):
            self.client.post(f"/manage/orders/{order.number}/refund/")
        self.assertEqual(Payment.objects.get().status, "refunded")

    def test_a_refused_step_changes_nothing(self):
        order = self.paid_order()
        services.cancel_order(order)
        reply = self.act(order, "ship", courier="Delhivery")
        self.assertContains(reply, "can&#x27;t become shipped")
        self.assertEqual((order.status, order.courier), ("cancelled", ""))

    def test_search_and_labels(self):
        order = self.paid_order()
        for words in [order.number[3:8], "meera", "98765", "customer@test"]:
            self.assertContains(self.client.get("/manage/orders/", {"q": words}), order.number)
        self.assertNotContains(self.client.get("/manage/orders/", {"q": "nobody"}), order.number)
        label = self.client.get(f"/manage/print/labels/?order={order.number}")
        for text in ["Meera Shah", "12 MG Road", "395007", "PREPAID"]:
            self.assertContains(label, text)
        services.cancel_order(order)
        self.assertRedirects(self.client.get(f"/manage/print/labels/?order={order.number}"), "/manage/orders/")


class PanelProductTests(PanelTestCase):
    def data(self, **changes):
        return {"name": "Vase", "category": self.category.pk, "price": "250", "stock": "3", "stock_was": "0", "is_active": "on", **changes}

    def test_add_edit_hide_and_delete(self):
        self.sign_in(self.admin)
        self.client.post("/manage/products/new/", self.data())
        vase = Product.objects.get(name="Vase")
        self.assertEqual((vase.stock, vase.seller, vase.is_active), (3, self.admin, True))
        hidden = self.data(name="Tall vase", stock_was="3")
        del hidden["is_active"]
        self.client.post(f"/manage/products/{vase.pk}/", hidden)
        vase.refresh_from_db()
        self.assertEqual((vase.name, vase.is_active, vase.stock), ("Tall vase", False, 3))
        self.client.post(f"/manage/products/{vase.pk}/delete/")
        self.assertFalse(Product.objects.filter(pk=vase.pk).exists())
        self.assertContains(self.client.post("/manage/products/new/", self.data(price="0")), "greater than or equal to 1")

    def test_a_sale_during_editing_is_not_lost(self):
        self.sign_in(self.admin)
        Product.objects.filter(pk=self.lamp.pk).update(stock=3)  # the page opened at 5, then 2 were sold
        self.client.post(f"/manage/products/{self.lamp.pk}/", self.data(stock="15", stock_was="5"))
        self.assertEqual(self.stock(self.lamp), 13)

    def test_a_fake_photo_is_refused(self):
        self.sign_in(self.admin)
        fake = SimpleUploadedFile("a.png", b"<script>", "image/png")
        self.assertContains(self.client.post("/manage/products/new/", self.data(image=fake)), "valid image")
        self.assertFalse(Product.objects.filter(name="Vase").exists())

    def test_categories(self):
        self.sign_in(self.admin)
        self.client.post("/manage/categories/", {"name": "Garden tools"})
        garden = Category.objects.get(slug="garden-tools")
        self.assertContains(self.client.post("/manage/categories/", {"name": "Garden  Tools!"}), "already a category")
        self.client.post(f"/manage/categories/{garden.pk}/", {"delete": ""})
        self.assertFalse(Category.objects.filter(pk=garden.pk).exists())
        reply = self.client.post(f"/manage/categories/{self.category.pk}/", {"delete": ""}, follow=True)
        self.assertContains(reply, "Move or delete")


class ComplaintTests(PanelTestCase):
    def test_ask_answer_reopen_and_close(self):
        order = self.paid_order()
        self.sign_in(self.customer)
        with self.captureOnCommitCallbacks(execute=True):
            for text in ["The lamp is broken", "Sent twice"]:
                self.client.post(f"/help/new/{order.number}/", {"reason": "damaged", "text": text})
        request = HelpRequest.objects.get()  # the second message joined the open request
        self.assertEqual(request.messages.count(), 2)
        self.assertEqual({m.to[0] for m in mail.outbox}, {"admin@test.in"})

        self.sign_in(self.admin)
        self.assertContains(self.client.get("/manage/complaints/"), "It arrived damaged")
        with self.captureOnCommitCallbacks(execute=True):
            self.client.post(f"/manage/complaints/{request.pk}/", {"text": "We'll send a new one"})
        self.assertEqual(mail.outbox[-1].to, ["customer@test.in"])
        self.assertIn("We'll send a new one", mail.outbox[-1].body)
        self.client.post(f"/manage/complaints/{request.pk}/", {"close": "", "text": ""})
        request.refresh_from_db()
        self.assertEqual(request.status, "closed")

        self.sign_in(self.customer)
        self.assertContains(self.client.get(f"/help/{request.pk}/"), "send a new one")
        self.client.post(f"/help/{request.pk}/", {"text": "Still broken"})
        request.refresh_from_db()
        self.assertEqual(request.status, "waiting")

    def test_other_customers_see_nothing(self):
        order = self.paid_order()
        request = HelpRequest.objects.create(order=order, reason="other")
        self.sign_in(self.stranger)
        for url in [f"/help/{request.pk}/", f"/help/new/{order.number}/"]:
            self.assertEqual(self.client.get(url).status_code, 404)
            self.assertEqual(self.client.post(url, {"reason": "other", "text": "Hi"}).status_code, 404)
        self.assertNotContains(self.client.get("/help/"), order.number)


class ReportTests(PanelTestCase):
    def test_sales_leave_out_cancelled_orders(self):
        self.paid_order(2)
        self.as_user(self.customer)
        self.add_to_cart(self.lamp)
        number = self.checkout("key-2").data["number"]
        self.client.post(f"/api/orders/{number}/pay/")
        self.client.post(f"/api/orders/{number}/pay/confirm/", {"outcome": "success"})
        services.cancel_order(Order.objects.get(number=number))
        self.sign_in(self.admin)
        page = self.client.get("/manage/reports/?period=today")
        numbers = page.context["numbers"]
        self.assertEqual((numbers["orders"], numbers["units"], numbers["sales"], numbers["refunds"]), (1, 2, 999, Decimal("499.5")))
        self.assertEqual([(row["product_name"], row["units"]) for row in page.context["best"]], [("Blue lamp", 2)])

    def test_periods_and_dates(self):
        order = self.paid_order()
        Order.objects.filter(pk=order.pk).update(created_at=timezone.now() - timedelta(days=100))
        today = timezone.localdate()
        start = today - timedelta(days=200)
        self.assertEqual(self.client.get("/manage/reports/").context["numbers"]["orders"], 0)
        page = self.client.get(f"/manage/reports/?from={start}&to={today}")
        self.assertTrue(page.context["chart"]["monthly"])
        self.assertEqual(sum(row["orders"] for row in page.context["chart"]["rows"]), 1)
        for bad in ["from=x&to=y", f"from={today}&to={start}", "period=nope"]:
            self.assertEqual(self.client.get(f"/manage/reports/?{bad}").context["period"], "30")

    def test_the_download_cannot_run_formulas(self):
        order = self.paid_order()
        Order.objects.filter(pk=order.pk).update(full_name="=1+1", phone="+91 9876543210")
        text = self.client.get("/manage/reports/download/").content.decode("utf-8-sig")
        self.assertIn(order.number, text)
        self.assertIn(",'=1+1,", text)
        self.assertIn(",'+91 9876543210,", text)
