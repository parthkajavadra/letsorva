from django.contrib.auth.models import Permission
from django.core import mail
from django.test import override_settings

from orders.emails import send_email
from orders.models import Order
from web.models import StoreDetails, current_store

from .helpers import ShopTestCase

DETAILS = {"legal_name": "Test Traders", "address": "1 Ring Road\nSurat 395002", "phone": "98765 43210", "email": "hello@test.in"}


@override_settings(MULTIPLE_SELLERS=False)
class StoreDetailsTests(ShopTestCase):
    def save(self, **changes):
        return self.client.post("/manage/store/", {**DETAILS, **changes})

    def test_saved_details_reach_labels_pages_and_emails(self):
        number = self.make_order()
        self.client.force_login(self.admin)
        label = f"/manage/print/labels/?order={number}"
        Order.objects.filter(number=number).update(status="paid")
        self.assertContains(self.client.get(label), "Your return address is missing")
        self.assertContains(self.client.get("/manage/"), "Your business address is missing")
        self.assertRedirects(self.save(), "/manage/store/")
        page = self.client.get(label)
        self.assertContains(page, "1 Ring Road<br>Surat 395002")
        self.assertContains(page, "Phone: 98765 43210")
        self.assertNotContains(page, "address is missing")
        self.assertNotContains(self.client.get("/manage/"), "address is missing")
        self.assertContains(self.client.get("/contact/"), "Test Traders")

    def test_emails_show_the_saved_address(self):
        StoreDetails.objects.create(**DETAILS)
        with self.captureOnCommitCallbacks(execute=True):
            send_email("customer@test.in", "Hello", order=Order.objects.get(number=self.make_order()))
        self.assertIn("hello@test.in", mail.outbox[0].alternatives[0][0])

    def test_wrong_details_are_refused(self):
        self.client.force_login(self.admin)
        for changes in [{"legal_name": ""}, {"address": ""}, {"address": "Ring Road, Surat"}, {"phone": "123"}, {"phone": "call me 9876543210"}, {"gstin": "24X"}, {"email": "x"}]:
            self.assertEqual(self.save(**changes).status_code, 200, changes)
        self.assertFalse(StoreDetails.objects.exists())

    @override_settings(STORE={"name": "Letsorva", "legal_name": "From env", "address": "Old", "phone": "", "email": "", "gstin": "24AAACC1206D1ZM", "grievance_officer": ""})
    def test_env_is_used_until_the_page_is_saved(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get("/manage/store/"), "From env")
        self.save()
        self.save(legal_name="Second name")
        self.assertEqual(StoreDetails.objects.count(), 1)
        store = current_store()
        self.assertEqual((store["name"], store["legal_name"], store["gstin"]), ("Letsorva", "Second name", ""))

    def test_only_staff_with_permission(self):
        self.client.force_login(self.customer)
        self.assertEqual(self.save().status_code, 403)
        self.customer.is_staff = True
        self.customer.save()
        self.assertEqual(self.client.get("/manage/store/").status_code, 403)
        self.customer.user_permissions.add(Permission.objects.get(codename="change_storedetails"))
        self.assertEqual(self.client.get("/manage/store/").status_code, 200)
