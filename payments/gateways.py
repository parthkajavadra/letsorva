"""
Everything specific to one payment provider. Each gateway has the same four methods, so the
rest of the code doesn't care which one is active. To add Stripe, write one more class here.
"""
import hashlib
import hmac
import logging
import uuid

import requests
from django.conf import settings
from rest_framework.exceptions import APIException

logger = logging.getLogger(__name__)


class GatewayUnavailable(APIException):
    status_code = 503
    default_detail = "Payments aren't available right now. You haven't been charged. Try again soon."
    default_code = "payment_unavailable"


def to_paise(amount):
    """Razorpay counts in whole paise: Rs 499.50 is 49950."""
    return int(amount * 100)


def valid_signature(secret, message, signature):
    """HMAC: only someone who knows the secret can produce the right signature for a message."""
    expected = hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()
    # compare_digest always takes the same time, so timing reveals nothing about the answer.
    return hmac.compare_digest(expected.encode(), str(signature).encode())


class TestGateway:
    """Pretends to be a payment provider, so you can develop without an account."""

    name = "test"

    def create_order(self, order):
        return f"test_{uuid.uuid4().hex}"

    def client_data(self, payment):
        return {}

    def verify(self, payment, data):
        """Returns the payment id if the customer really paid, otherwise None."""
        return f"testpay_{uuid.uuid4().hex}" if data.get("outcome") == "success" else None

    def refund(self, payment):
        """Returns the full amount to the customer and returns the refund id."""
        return f"testrefund_{payment.pk}"


class RazorpayGateway:
    name = "razorpay"

    def create_order(self, order):
        try:
            response = requests.post(
                "https://api.razorpay.com/v1/orders",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json={"amount": to_paise(order.total), "currency": settings.CURRENCY, "receipt": order.number},
                timeout=10,
            )
            response.raise_for_status()
            return response.json()["id"]
        except (requests.RequestException, KeyError, ValueError) as error:
            logger.error("Razorpay order for %s failed: %s", order.number, error)
            raise GatewayUnavailable()

    def client_data(self, payment):
        """What Razorpay's payment window needs. The key id is public; the secret never leaves here."""
        return {
            "key": settings.RAZORPAY_KEY_ID,
            "order_id": payment.provider_order_id,
            "amount": to_paise(payment.amount),
            "currency": settings.CURRENCY,
        }

    def verify(self, payment, data):
        # The order id comes from our database, so a signature for another order won't match.
        payment_id = str(data.get("razorpay_payment_id", ""))
        message = f"{payment.provider_order_id}|{payment_id}".encode()
        signature = data.get("razorpay_signature", "")
        return payment_id if payment_id and valid_signature(settings.RAZORPAY_KEY_SECRET, message, signature) else None

    def refund(self, payment):
        try:
            response = requests.post(
                f"https://api.razorpay.com/v1/payments/{payment.provider_payment_id}/refund",
                auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                json={"amount": to_paise(payment.amount)},
                # Razorpay's own idempotency: a repeated request returns the first refund.
                headers={"X-Refund-Idempotency": f"refund-{payment.order.number}"},
                timeout=20,
            )
            response.raise_for_status()
            refund = response.json()
            if refund.get("status") == "failed":
                raise ValueError("refund failed")
            return refund["id"]
        except (requests.RequestException, KeyError, ValueError) as error:
            logger.error("Refund for %s failed: %s", payment.order.number, error)
            raise GatewayUnavailable("Razorpay didn't accept the refund. Check the payment in its dashboard, then try again.")


def active_gateway():
    """Razorpay when its keys are set, otherwise the test gateway (development only)."""
    if settings.RAZORPAY_KEY_ID and settings.RAZORPAY_KEY_SECRET:
        return RazorpayGateway()
    return gateway_named("test")


def gateway_named(name):
    if name == "razorpay":
        return RazorpayGateway()
    if name == "test" and settings.ALLOW_TEST_GATEWAY:
        return TestGateway()
    raise GatewayUnavailable()
