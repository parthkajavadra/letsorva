"""Invoices, credit notes and the GST report."""
from datetime import date
from decimal import Decimal as D
from random import Random
from unittest import TestCase
from unittest.mock import patch

from django.conf import settings
from django.test import override_settings
from django.utils import timezone

from billing.gst import financial_year, share_delivery, split_tax, valid_gstin
from billing.models import Counter, Document
from catalog.models import Product
from letsorva.exceptions import Conflict
from orders import services
from orders.models import Order
from orders.states import STATES, state_code

from .test_panel import PanelTestCase

GUJARAT = "24AAACH7409R1Z" + next(c for c in "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ" if valid_gstin("24AAACH7409R1Z" + c))


def store(**changes):
    return override_settings(STORE={**settings.STORE, "legal_name": "Test Traders", "address": "1 Ring Road\nSurat 395002", "gstin": GUJARAT, **changes})


class ArithmeticTests(TestCase):
    def test_tax_is_taken_out_of_the_price(self):
        # Worked out by hand: 1180 at 18% is 1000 + 180.
        self.assertEqual(split_tax(D(1180), D(18), False), (D("1000.00"), D("90.00"), D("90.00"), 0))
        self.assertEqual(split_tax(D(1180), D(18), True), (D("1000.00"), 0, 0, D("180.00")))
        self.assertEqual(split_tax(D(449), D(5), True), (D("427.62"), 0, 0, D("21.38")))  # 449 x 5 / 105 = 21.38
        self.assertEqual(split_tax(D(100), D(0), False), (D(100), 0, 0, 0))

    def test_the_parts_always_add_up_to_the_price(self):
        random = Random(1)
        for _ in range(3000):
            price, rate = D(random.randint(1, 5_000_000)) / 100, D(random.choice(settings.GST_RATES))
            for interstate in (True, False):
                parts = split_tax(price, rate, interstate)
                self.assertEqual(sum(parts), price)
                self.assertEqual(parts[1], parts[2])
                self.assertTrue(all(part >= 0 for part in parts))

    def test_delivery_is_shared_by_value(self):
        self.assertEqual(share_delivery(D(79), {D(18): D(500)}), {D(18): D(79)})
        shares = share_delivery(D(79), {D(5): D(100), D(18): D(200)})
        self.assertEqual(shares, {D(5): D("26.33"), D(18): D("52.67")})

    def test_gst_numbers(self):
        self.assertTrue(valid_gstin("27AAPFU0939F1ZV"))  # a widely published example
        for wrong in ["27AAPFU0939F1ZW", "28AAPFU0939F1ZV", "27AAPFU0939F1Z", "", "27aapfu0939f1zv", "27APAFU0939F1ZV"]:
            self.assertFalse(valid_gstin(wrong), wrong)

    def test_years_and_states(self):
        self.assertEqual([financial_year(date(*d)) for d in [(2027, 3, 31), (2027, 4, 1), (2099, 4, 1)]], ["26-27", "27-28", "99-00"])
        self.assertEqual((state_code(" gujarat "), state_code("Jammu & Kashmir"), state_code("Gujrat")), ("24", "01", None))
        self.assertEqual(len(STATES), 36)  # 28 states and 8 union territories


class BillingTestCase(PanelTestCase):
    def setUp(self):
        super().setUp()
        Product.objects.filter(pk=self.lamp.pk).update(price=1180, gst_rate=18, hsn_code="9405", stock=50)
        Product.objects.filter(pk=self.rug.pk).update(price=1050, gst_rate=5, hsn_code="5703", stock=50)
        chosen = store()
        chosen.enable()
        self.addCleanup(chosen.disable)

    def order_of(self, *products, key="k", **address):
        self.as_user(self.customer)
        for product in products:
            self.add_to_cart(product)
        reply = self.checkout(key, **address)
        self.assertEqual(reply.status_code, 201, reply.data)
        Order.objects.filter(number=reply.data["number"]).update(status="paid")
        self.sign_in(self.admin)
        return Order.objects.get(number=reply.data["number"])

    def ship(self, order):
        with self.captureOnCommitCallbacks(execute=True):
            services.ship_order(order, "India Post", "X1")
        return order.documents.filter(kind="invoice").first()


class InvoiceTests(BillingTestCase):
    def test_shipping_makes_the_invoice(self):
        order = self.order_of(self.lamp)
        self.assertEqual(Document.objects.count(), 0)
        invoice = self.ship(order)
        self.assertEqual((invoice.title, invoice.taxable, invoice.cgst, invoice.sgst, invoice.igst, invoice.total), ("Tax invoice", 1000, 90, 90, 0, 1180))
        year = financial_year(timezone.localdate())
        self.assertEqual(invoice.number, f"INV/{year}/00001")
        page = self.client.get(f"/manage/print/document/{invoice.pk}/?copies=3")
        for text in ["Tax invoice", GUJARAT, "Test Traders", "Meera Shah", "12 MG Road", "Gujarat (24)", "9405", "CGST", "SGST", "₹1,000", "₹90", "₹1,180",
                     "Original for recipient", "Triplicate for supplier", "reverse charge: No", "Authorised signatory"]:
            self.assertContains(page, text)
        self.assertNotContains(page, "IGST")

    def test_another_state_pays_igst_and_delivery_is_taxed_too(self):
        with override_settings(SHIPPING_FEE=D(79), FREE_SHIPPING_FROM=D(99999)):
            order = self.order_of(self.lamp, self.rug, state="maharashtra")
        invoice = self.ship(order)
        self.assertEqual((invoice.interstate, invoice.state, invoice.cgst, invoice.total), (True, "Maharashtra", 0, order.total))
        lines = [(line.description, line.hsn, line.rate, line.total) for line in invoice.lines.all()]
        # 79 shared over 1050 and 1180
        self.assertEqual(lines, [("Blue lamp", "9405", 18, 1180), ("Red rug", "5703", 5, 1050), ("Delivery", "5703", 5, D("37.20")), ("Delivery", "9405", 18, D("41.80"))])
        self.assertEqual(invoice.igst, 180 + 50 + D("1.77") + D("6.38"))
        self.assertContains(self.client.get(f"/manage/print/invoices/?order={order.number}"), "IGST")

    def test_the_name_of_the_document(self):
        Product.objects.filter(pk=self.rug.pk).update(gst_rate=0)
        self.assertEqual(self.ship(self.order_of(self.rug, key="a")).title, "Bill of supply")
        self.assertEqual(self.ship(self.order_of(self.rug, self.lamp, key="b")).title, "Invoice-cum-bill of supply")
        union = self.ship(self.order_of(self.lamp, key="c", state="Ladakh"))
        self.assertEqual((union.interstate, union.state_tax_name), (True, "UTGST"))

    def test_without_a_gst_number_no_tax_is_shown(self):
        with store(gstin=""):
            Product.objects.update(gst_rate=None)
            invoice = self.ship(self.order_of(self.lamp))
            page = self.client.get(f"/manage/print/document/{invoice.pk}/")
            self.assertNotContains(page, "GST")
            self.assertNotContains(page, "HSN")
        self.assertEqual((invoice.title, invoice.taxable, invoice.total, invoice.cgst), ("Invoice", 1180, 1180, 0))

    def test_a_missing_detail_never_stops_the_parcel(self):
        Product.objects.filter(pk=self.lamp.pk).update(gst_rate=None)
        order = self.order_of(self.lamp)
        self.assertIsNone(self.ship(order))
        order.refresh_from_db()
        self.assertEqual(order.status, "shipped")
        dashboard = self.client.get("/manage/")
        self.assertContains(dashboard, "1 shipped order without an invoice")
        self.assertContains(dashboard, "1 product without a GST rate")
        self.assertContains(self.client.get("/manage/orders/?status=no_invoice"), order.number)
        self.assertContains(self.client.get("/manage/products/?show=no-gst"), "Blue lamp")
        make = lambda: self.client.post("/manage/make/invoices/", {"order": order.number}, follow=True)
        self.assertContains(make(), "Set the GST rate of Blue lamp")
        self.assertEqual(Counter.objects.count(), 0)  # no number was used up
        Product.objects.filter(pk=self.lamp.pk).update(gst_rate=18)
        for changes, words in [({"address": ""}, "Add them in Store details"), ({"gstin": "24X"}, "GST number isn")]:
            with store(**changes):
                self.assertContains(make(), words)
        self.assertContains(make(), "Invoice made")
        self.assertNotContains(self.client.get("/manage/"), "without an invoice")

    def test_a_deleted_product_uses_the_rate_from_the_sale(self):
        order = self.order_of(self.lamp)
        self.lamp.delete()
        self.assertEqual(self.ship(order).lines.get().rate, 18)

    def test_an_invoice_never_changes(self):
        order = self.order_of(self.lamp)
        invoice = self.ship(order)
        Product.objects.filter(pk=self.lamp.pk).update(gst_rate=5, name="New name")
        Order.objects.filter(pk=order.pk).update(full_name="Someone else")
        with store(address="Moved"):
            page = self.client.get(f"/manage/print/document/{invoice.pk}/")
        for text in ["Ring Road", "Meera Shah", "Blue lamp", "₹90"]:
            self.assertContains(page, text)
        for change in (invoice.save, invoice.delete):
            self.assertRaises(TypeError, change)

    def test_numbers_have_no_gaps_and_restart_in_april(self):
        for n in range(3):
            order = self.order_of(self.lamp, key=str(n))
            if n == 1:  # saving fails halfway
                with patch("billing.services.Line.objects.bulk_create", side_effect=RuntimeError), self.assertRaises(RuntimeError):
                    self.ship(order)
            self.ship(order)
            self.client.post("/manage/make/invoices/", {"order": order.number})  # again: still one invoice
        self.assertEqual([d.number[-5:] for d in Document.objects.order_by("id")], ["00001", "00002", "00003"])
        order = self.order_of(self.lamp, key="april")
        with patch("billing.services.timezone.localdate", return_value=date(2031, 4, 1)):
            self.assertEqual(self.ship(order).number, "INV/31-32/00001")

    def test_many_at_once(self):
        orders = [self.order_of(self.lamp, key=str(n)) for n in range(2)]
        chosen = "&".join(f"order={o.number}" for o in orders)
        self.assertContains(self.client.get(f"/manage/print/invoices/?{chosen}"), "Make 2 invoices?")
        self.assertEqual(Document.objects.count(), 0)  # looking makes nothing
        page = self.client.post("/manage/make/invoices/", {"order": [o.number for o in orders]}, follow=True)
        for invoice in Document.objects.all():
            self.assertContains(page, invoice.number)


class CreditNoteTests(BillingTestCase):
    def test_a_return_takes_the_invoice_back(self):
        order = self.order_of(self.lamp)
        invoice = self.ship(order)
        services.return_order(order)
        note = order.documents.get(kind="credit_note")
        self.assertEqual((note.number[:3], note.invoice, note.total, note.cgst, note.lines.count()), ("CN/", invoice, 1180, 90, 1))
        self.assertEqual(invoice.lines.count(), 1)  # the invoice keeps its own lines
        page = self.client.get(f"/manage/print/document/{note.pk}/")
        self.assertContains(page, "Credit note")
        self.assertContains(page, invoice.number)

    def test_cancelling_before_and_after_the_invoice(self):
        plain, invoiced = self.order_of(self.lamp, key="a"), self.order_of(self.lamp, key="b")
        self.client.post("/manage/make/invoices/", {"order": invoiced.number})
        for order in (plain, invoiced):
            services.cancel_order(order)
            services.cancel_order(order)
        self.assertEqual((plain.documents.count(), invoiced.documents.count()), (0, 2))
        self.assertContains(self.client.post("/manage/make/invoices/", {"order": plain.number}, follow=True), "doesn&#x27;t get an invoice")


class WhoSeesInvoicesTests(BillingTestCase):
    def test_customers_see_their_own(self):
        order = self.order_of(self.lamp)
        self.ship(order)
        self.sign_in(self.customer)
        self.assertEqual(self.client.get(f"/api/orders/{order.number}/").data["documents"], ["invoice"])
        self.assertContains(self.client.get(f"/orders/{order.number}/invoice/"), "Tax invoice")
        self.assertEqual(self.client.get(f"/orders/{order.number}/credit-note/").status_code, 404)
        self.sign_in(self.stranger)
        self.assertEqual(self.client.get(f"/orders/{order.number}/invoice/").status_code, 404)
        self.client.logout()
        self.assertIn("/login/", self.client.get(f"/orders/{order.number}/invoice/")["Location"])

    def test_the_panel_pages_are_for_admins(self):
        order = self.order_of(self.lamp)
        invoice = self.ship(order)
        for user, status in [(self.admin, 200), (self.customer, 403)]:
            self.sign_in(user)
            for page in [f"print/invoices/?order={order.number}", f"print/document/{invoice.pk}/", "reports/gst/", "reports/gst/download/"]:
                self.assertEqual(self.client.get("/manage/" + page).status_code, status, page)
        self.assertEqual(self.client.post("/manage/make/invoices/", {"order": order.number}).status_code, 403)

    def test_checkout_needs_a_real_state(self):
        self.as_user(self.customer)
        self.add_to_cart(self.lamp)
        self.assertEqual(self.checkout(state="Gujrat").status_code, 400)
        self.assertEqual(self.checkout("k2", state="GUJARAT").data["state"], "Gujarat")

    def test_other_sellers_make_their_own(self):
        order = self.order_of(self.lamp)
        with override_settings(MULTIPLE_SELLERS=True):
            self.assertIsNone(self.ship(order))
            with self.assertRaises(Conflict):
                from billing.services import make_invoice
                make_invoice(order)


class GstReportTests(BillingTestCase):
    def test_the_totals(self):
        self.ship(self.order_of(self.lamp, self.rug, key="a"))
        self.ship(self.order_of(self.lamp, key="b", state="Kerala"))
        returned = self.order_of(self.lamp, key="c")
        self.ship(returned)
        services.return_order(returned)
        page = self.client.get("/manage/reports/gst/?period=today")
        report = page.context["report"]
        self.assertEqual({name: D(value) for name, value in report["total"].items()},
                         {"net_taxable": 3000, "net_cgst": 115, "net_sgst": 115, "net_igst": 180, "net_total": 3410})
        self.assertEqual([(row["count"], row["first"][-5:], row["last"][-5:]) for row in report["kinds"]], [(3, "00001", "00003"), (1, "00001", "00001")])
        self.assertEqual([(r["document__state"], r["rate"], D(r["net_taxable"])) for r in report["states"]], [("Gujarat", 5, 1000), ("Gujarat", 18, 1000), ("Kerala", 18, 1000)])
        self.assertEqual([(r["hsn"], r["units"]) for r in report["codes"]], [("5703", 1), ("9405", 2)])
        rows = self.client.get("/manage/reports/gst/download/?period=today").content.decode("utf-8-sig").splitlines()
        self.assertEqual(len(rows), 6)
        self.assertTrue(rows[-1].startswith("Credit note,CN/") and rows[-1].endswith(",-1,18.00,-1000.00,-90.00,-90.00,0.00,-1180.00"), rows[-1])
        self.assertEqual(self.client.get("/manage/reports/gst/").context["period"], "last-month")

    def test_product_form(self):
        page = self.client.get(f"/manage/products/{self.lamp.pk}/") if self.sign_in(self.admin) is None else None
        self.assertContains(page, '<option value="18" selected>18%</option>')
        data = {"name": "Vase", "category": self.category.pk, "price": "250", "stock": "3", "stock_was": "0", "is_active": "on"}
        self.assertContains(self.client.post("/manage/products/new/", {**data, "hsn_code": "123"}), "4, 6 or 8 digits")
        self.assertContains(self.client.post("/manage/products/new/", {**data, "gst_rate": "17"}), "valid choice")
        self.client.post("/manage/products/new/", {**data, "gst_rate": "0.25", "hsn_code": "7102"})
        self.assertEqual(Product.objects.get(name="Vase").gst_rate, D("0.25"))
        self.client.post("/manage/products/new/", {**data, "name": "Plain", "gst_rate": ""})
        self.assertIsNone(Product.objects.get(name="Plain").gst_rate)
