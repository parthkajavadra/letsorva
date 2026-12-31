import hashlib
import hmac
import json
from unittest.mock import patch

import requests
from django.core import mail
from django.test import override_settings

from orders.models import Order
from payments.models import Payment

from orders import services
from payments.gateways import GatewayUnavailable
from payments.services import send_refund

from .helpers import ShopTestCase

RAZORPAY = {"RAZORPAY_KEY_ID": "rzp_test_id", "RAZORPAY_KEY_SECRET": "key-secret", "RAZORPAY_WEBHOOK_SECRET": "hook-secret"}


def sign(secret, message):
    return hmac.new(secret.encode(), message.encode(), hashlib.sha256).hexdigest()


@override_settings(ALLOW_TEST_GATEWAY=True, RAZORPAY_KEY_ID="", RAZORPAY_KEY_SECRET="")
class TestGatewayTests(ShopTestCase):
    def setUp(self):
        super().setUp()
        self.url = f"/api/orders/{self.make_order()}/"

    def pay(self, outcome):
        self.client.post(self.url + "pay/")
        return self.client.post(self.url + "pay/confirm/", {"outcome": outcome})

    def test_declined_payment_can_be_retried(self):
        self.assertEqual(self.pay("failure").status_code, 400)
        self.assertEqual(self.client.get(self.url).data["status"], "pending")
        self.assertEqual(self.pay("success").data["status"], "paid")

    def test_paying_twice_records_one_payment(self):
        self.pay("success")
        first = Payment.objects.get().provider_payment_id
        again = self.client.post(self.url + "pay/confirm/", {"outcome": "success"})
        self.assertEqual((again.status_code, again.data["status"]), (200, "paid"))
        self.assertEqual(Payment.objects.get().provider_payment_id, first)
        self.assertEqual(self.client.post(self.url + "pay/").status_code, 409)

    def test_paid_order_can_be_cancelled_until_it_ships(self):
        self.pay("success")
        reply = self.client.post(self.url + "cancel/")
        self.assertEqual((reply.data["status"], reply.data["refund"]), ("cancelled", "due"))
        self.assertEqual(self.stock(self.lamp), 5)

    def test_shipped_order_cannot_be_cancelled(self):
        self.pay("success")
        Order.objects.update(status="shipped")
        self.assertEqual(self.client.post(self.url + "cancel/").status_code, 409)
        self.assertEqual(Payment.objects.get().status, "captured")

    def test_sellers_see_only_their_own_paid_items(self):
        self.as_user(self.seller)
        self.assertEqual(self.client.get("/api/orders/sales/").data["count"], 0)
        self.as_user(self.customer)
        self.pay("success")
        for user, count in [(self.seller, 1), (self.other_seller, 0)]:
            self.as_user(user)
            self.assertEqual(self.client.get("/api/orders/sales/").data["count"], count)
        self.as_user(self.customer)
        self.assertEqual(self.client.get("/api/orders/sales/").status_code, 403)

    def test_test_gateway_is_off_in_production(self):
        self.client.post(self.url + "pay/")
        with override_settings(ALLOW_TEST_GATEWAY=False):
            self.assertEqual(self.client.post(self.url + "pay/confirm/", {"outcome": "success"}).status_code, 503)
        self.assertEqual(Order.objects.get().status, "pending")


@override_settings(**RAZORPAY)
class RazorpayTests(ShopTestCase):
    """Razorpay's server is replaced by a fake reply; our own checks run for real."""

    def setUp(self):
        super().setUp()
        self.url = f"/api/orders/{self.make_order()}/"
        with patch("payments.gateways.requests.post") as self.fake_post:
            self.fake_post.return_value.json.return_value = {"id": "order_1"}
            self.started = self.client.post(self.url + "pay/")
            self.client.post(self.url + "pay/")

    def webhook(self, event_id="evt_1", secret="hook-secret", amount=49950, event="payment.captured"):
        entity = {"id": "pay_1", "order_id": "order_1", "amount": amount, "currency": "INR"}
        body = json.dumps({"event": event, "payload": {"payment": {"entity": entity}}})
        self.client.force_authenticate(None)
        return self.client.post(
            "/api/payments/webhook/razorpay/", body, content_type="application/json",
            headers={"X-Razorpay-Signature": sign(secret, body), "X-Razorpay-Event-Id": event_id},
        )

    def status(self):
        return Order.objects.get().status

    def test_starting_twice_creates_one_razorpay_order_in_paise(self):
        self.assertEqual(self.fake_post.call_count, 1)
        self.assertEqual(self.fake_post.call_args.kwargs["json"]["amount"], 49950)
        self.assertEqual(self.started.data["order_id"], "order_1")
        self.assertNotIn("key-secret", str(self.started.data))

    def test_only_a_correctly_signed_result_is_accepted(self):
        for signature in ["", "wrong", "é", sign("key-secret", "order_2|pay_1")]:
            data = {"razorpay_payment_id": "pay_1", "razorpay_signature": signature}
            self.assertEqual(self.client.post(self.url + "pay/confirm/", data).status_code, 400)
        self.assertEqual(self.status(), "pending")
        data = {"razorpay_payment_id": "pay_1", "razorpay_signature": sign("key-secret", "order_1|pay_1")}
        self.assertEqual(self.client.post(self.url + "pay/confirm/", data).data["status"], "paid")

    def test_webhook_alone_marks_the_order_paid_and_repeats_are_ignored(self):
        self.assertEqual(self.webhook().status_code, 200)
        self.assertEqual(self.status(), "paid")
        self.assertEqual(self.webhook().data["detail"], "Already handled.")
        self.assertEqual(self.webhook(event_id="evt_2").status_code, 200)
        self.assertEqual(Payment.objects.get().status, "captured")

    def test_bad_webhooks_change_nothing(self):
        self.assertEqual(self.webhook(secret="attacker").status_code, 400)
        self.webhook(event_id="evt_2", amount=100)
        self.webhook(event_id="evt_3", event="payment.failed")
        self.assertEqual(self.status(), "pending")

    def test_paying_after_cancellation_is_flagged_for_refund(self):
        self.client.post(self.url + "cancel/")
        self.webhook()
        self.assertEqual((self.status(), Payment.objects.get().status, self.stock(self.lamp)), ("cancelled", "refund_due", 5))

    def test_refund_is_sent_once_with_an_idempotency_key(self):
        self.webhook()
        with self.captureOnCommitCallbacks(execute=True):
            services.cancel_order(Order.objects.get())
        self.assertEqual(self.webhook(event_id="evt_late").status_code, 200)  # changes nothing
        with patch("payments.gateways.requests.post") as fake, self.captureOnCommitCallbacks(execute=True):
            fake.return_value.json.return_value = {"id": "rfnd_1", "status": "processed"}
            send_refund(Payment.objects.get())
            send_refund(Payment.objects.get())
        self.assertEqual(fake.call_count, 1)
        self.assertIn("/payments/pay_1/refund", fake.call_args.args[0])
        self.assertEqual(fake.call_args.kwargs["json"], {"amount": 49950})
        self.assertEqual(fake.call_args.kwargs["headers"]["X-Refund-Idempotency"], f"refund-{Order.objects.get().number}")
        self.assertEqual(Payment.objects.get().status, "refunded")
        self.assertEqual([m.subject.split(" LS")[0] for m in mail.outbox], ["Order", "Refund sent for order"])

    def test_failed_refund_stays_due(self):
        self.webhook()
        services.cancel_order(Order.objects.get())
        with patch("payments.gateways.requests.post") as fake:
            fake.return_value.json.return_value = {"id": "rfnd_1", "status": "failed"}
            with self.assertRaises(GatewayUnavailable):
                send_refund(Payment.objects.get())
        self.assertEqual(Payment.objects.get().status, "refund_due")

    def test_provider_being_down_is_a_clean_error(self):
        Payment.objects.all().delete()
        with patch("payments.gateways.requests.post", side_effect=requests.ConnectionError):
            self.assertEqual(self.client.post(self.url + "pay/").status_code, 503)
        self.assertEqual(Payment.objects.count(), 0)
