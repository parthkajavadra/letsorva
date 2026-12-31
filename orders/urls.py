from django.urls import path

from payments import api as payments_api

from . import api

urlpatterns = [
    path("", api.OrderListView.as_view(), name="orders"),
    path("sales/", api.SalesView.as_view(), name="sales"),
    path("<str:number>/", api.OrderDetailView.as_view(), name="order"),
    path("<str:number>/cancel/", api.CancelOrderView.as_view(), name="order-cancel"),
    path("<str:number>/pay/", payments_api.StartPaymentView.as_view(), name="order-pay"),
    path("<str:number>/pay/confirm/", payments_api.ConfirmPaymentView.as_view(), name="order-pay-confirm"),
]
