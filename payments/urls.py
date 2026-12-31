from django.urls import path

from . import api

urlpatterns = [
    path("webhook/razorpay/", api.RazorpayWebhookView.as_view(), name="razorpay-webhook"),
]
