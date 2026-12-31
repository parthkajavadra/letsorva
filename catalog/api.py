from django.db import transaction
from django.db.models import ProtectedError
from drf_spectacular.utils import OpenApiParameter, extend_schema
from django_filters.rest_framework import DjangoFilterBackend
from rest_framework import viewsets
from rest_framework.exceptions import NotAuthenticated

from letsorva.exceptions import Conflict

from .filters import ProductFilter
from .models import Category, Product
from .permissions import IsAdminOrReadOnly, ProductPermission
from .serializers import CategorySerializer, ProductSerializer


class CategoryViewSet(viewsets.ModelViewSet):
    queryset = Category.objects.all()
    serializer_class = CategorySerializer
    permission_classes = [IsAdminOrReadOnly]
    pagination_class = None
    lookup_field = "slug"

    def perform_destroy(self, category):
        try:
            category.delete()
        except ProtectedError:
            raise Conflict("Move or delete this category's products first.")


class ProductViewSet(viewsets.ModelViewSet):
    """
    One class gives all of CRUD:
    GET list, POST create, GET detail, PUT/PATCH update, DELETE destroy.
    """

    queryset = Product.objects.all()
    serializer_class = ProductSerializer
    permission_classes = [ProductPermission]
    filter_backends = [DjangoFilterBackend]
    filterset_class = ProductFilter
    lookup_field = "slug"

    def get_queryset(self):
        # select_related fetches category and seller in the same query (avoids N+1 queries).
        products = Product.objects.select_related("category", "seller")
        user = self.request.user

        if self.action == "list":
            if self.request.query_params.get("mine") == "1":
                if not user.is_authenticated:
                    raise NotAuthenticated()
                return products.filter(seller=user)
            return products.visible()

        # A hidden product is a 404 for everyone except its seller and admins.
        if user.is_authenticated and user.is_staff:
            return products
        return products.visible() | products.filter(seller_id=user.pk)

    def filter_queryset(self, queryset):
        # Filters belong to the list. Without this, ?search= could turn a detail page into a 404.
        return super().filter_queryset(queryset) if self.action == "list" else queryset

    @extend_schema(parameters=[OpenApiParameter("mine", str, description="1 = only my own products, including hidden ones")])
    def list(self, request, *args, **kwargs):
        return super().list(request, *args, **kwargs)

    def perform_create(self, serializer):
        # The owner is whoever is signed in. It's never read from the request body.
        serializer.save(seller=self.request.user)

    def perform_update(self, serializer):
        # Saving writes every column. Re-reading under a lock keeps a checkout that is reducing
        # the stock at this moment from being overwritten with an old number.
        with transaction.atomic():
            serializer.instance = (
                Product.objects.select_related("category", "seller")
                .select_for_update(of=("self",))
                .get(pk=serializer.instance.pk)
            )
            serializer.save()
