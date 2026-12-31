import json
import logging

from django.conf import settings
from django.db import IntegrityError, transaction
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema
from rest_framework import permissions
from rest_framework.exceptions import ValidationError
from rest_framework.generics import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from orders.models import Order
from orders.serializers import OrderSerializer

from .gateways import gateway_named, to_paise, valid_signature
from .models import Payment, WebhookEvent
from .services import mark_paid, start_payment

logger = logging.getLogger(__name__)


class StartPaymentView(APIView):
    @extend_schema(request=None, responses=OpenApiTypes.OBJECT)
    def post(self, request, number):
        """Step 1: get what the browser needs to open the payment window."""
        order = get_object_or_404(Order, number=number, user=request.user)
        payment = start_payment(order)
        return Response({"gateway": payment.gateway, **gateway_named(payment.gateway).client_data(payment)})


class ConfirmPaymentView(APIView):
    @extend_schema(request=OpenApiTypes.OBJECT, responses=OrderSerializer)
    def post(self, request, number):
        """Step 2: the browser says "I paid". We believe it only if the gateway can verify it."""
        payment = get_object_or_404(Payment, order__number=number, order__user=request.user)

        if payment.status == Payment.Status.CREATED:
            payment_id = gateway_named(payment.gateway).verify(payment, request.data)
            if payment_id is None:
                raise ValidationError({"detail": "The payment didn't go through. Your order is saved, so you can try again."})
            mark_paid(payment, payment_id)

        order = Order.objects.get(pk=payment.order_id)
        return Response(OrderSerializer(order).data)


class RazorpayWebhookView(APIView):
    """
    Razorpay's server tells our server about payments. This works even if the customer closes
    the browser right after paying. There is no login: the signature proves who sent it.
    """

    authentication_classes = []
    permission_classes = [permissions.AllowAny]

    @extend_schema(exclude=True)
    def post(self, request):
        secret = settings.RAZORPAY_WEBHOOK_SECRET
        signature = request.headers.get("X-Razorpay-Signature", "")
        # The signature covers the exact bytes sent, so check it before parsing anything.
        if not secret or not valid_signature(secret, request.body, signature):
            logger.warning("Rejected a webhook with an invalid signature.")
            return Response({"detail": "Invalid signature."}, status=400)

        event = json.loads(request.body)
        event_id = request.headers.get("X-Razorpay-Event-Id", "")
        if not event_id:
            return Response({"detail": "Missing event id."}, status=400)

        # Saved together: if handling fails, the event is forgotten and Razorpay's retry works.
        with transaction.atomic():
            try:
                with transaction.atomic():
                    WebhookEvent.objects.create(event_id=event_id, event_type=event.get("event", ""))
            except IntegrityError:
                return Response({"detail": "Already handled."})
            if event.get("event") == "payment.captured":
                self.payment_captured(event["payload"]["payment"]["entity"])
        return Response({"detail": "OK"})

    def payment_captured(self, entity):
        payment = Payment.objects.filter(gateway="razorpay", provider_order_id=entity.get("order_id")).first()
        if payment is None:
            return logger.warning("Webhook for an unknown order: %s", entity.get("order_id"))
        if entity["amount"] != to_paise(payment.amount) or entity["currency"] != settings.CURRENCY:
            return logger.error("Webhook amount doesn't match order %s", payment.order)
        mark_paid(payment, entity["id"])
