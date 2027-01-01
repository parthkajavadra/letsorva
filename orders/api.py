from django.conf import settings
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, extend_schema
from rest_framework import generics, permissions
from rest_framework.response import Response
from rest_framework.views import APIView

from . import idempotency, services
from .models import Order, OrderItem
from .serializers import CheckoutSerializer, OrderSerializer, SaleSerializer


class IsSeller(permissions.BasePermission):
    def has_permission(self, request, view):
        return settings.MULTIPLE_SELLERS and request.user.is_authenticated and request.user.is_seller


class OrderListView(generics.ListAPIView):
    """GET: my orders. POST: check out."""

    serializer_class = OrderSerializer

    def get_queryset(self):
        return Order.objects.filter(user_id=self.request.user.pk).select_related("payment").prefetch_related("items__product", "documents")

    @extend_schema(
        request=CheckoutSerializer,
        responses={201: OrderSerializer},
        parameters=[OpenApiParameter("Idempotency-Key", OpenApiTypes.STR, OpenApiParameter.HEADER, required=True)],
    )
    def post(self, request):
        key = idempotency.get_key(request)
        serializer = CheckoutSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        address = dict(serializer.validated_data)
        expected_total = address.pop("expected_total", None)

        def checkout():
            order = services.place_order(request.user, address, expected_total)
            return 201, OrderSerializer(order).data

        payload = {**address, "expected_total": str(expected_total)}
        status_code, body, replayed = idempotency.run_once(request.user, key, payload, checkout)
        return Response(body, status=status_code, headers={"Idempotent-Replayed": str(replayed).lower()})


class OrderDetailView(generics.RetrieveAPIView):
    serializer_class = OrderSerializer
    lookup_field = "number"

    def get_queryset(self):
        # Another customer's order is a 404, which doesn't even confirm that it exists.
        return Order.objects.filter(user_id=self.request.user.pk).select_related("payment").prefetch_related("items__product", "documents")


class CancelOrderView(APIView):
    @extend_schema(request=None, responses=OrderSerializer)
    def post(self, request, number):
        order = generics.get_object_or_404(Order, number=number, user=request.user)
        return Response(OrderSerializer(services.cancel_order(order)).data)


class SalesView(generics.ListAPIView):
    """The signed-in seller's sold items. Unpaid and cancelled orders are left out."""

    serializer_class = SaleSerializer
    permission_classes = [IsSeller]

    def get_queryset(self):
        sold = [Order.Status.PAID, Order.Status.SHIPPED, Order.Status.DELIVERED]
        return (
            OrderItem.objects.filter(seller_id=self.request.user.pk, order__status__in=sold)
            .select_related("order")
            .order_by("-id")
        )
