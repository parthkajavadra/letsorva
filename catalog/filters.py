import django_filters
from django.db.models import Q

from .models import Product


class ProductFilter(django_filters.FilterSet):
    """Turns ?search=lamp&category=home&min_price=500 into a database query."""

    search = django_filters.CharFilter(method="filter_search")
    category = django_filters.CharFilter(field_name="category__slug")
    min_price = django_filters.NumberFilter(field_name="price", lookup_expr="gte")
    max_price = django_filters.NumberFilter(field_name="price", lookup_expr="lte")
    in_stock = django_filters.BooleanFilter(method="filter_in_stock")
    ordering = django_filters.OrderingFilter(fields=["price", "name", "created_at"])

    class Meta:
        model = Product
        fields = []

    def filter_search(self, queryset, name, value):
        # Every word must match somewhere, so "blue lamp" finds "Lamp, blue glass".
        for word in value.split():
            queryset = queryset.filter(
                Q(name__icontains=word) | Q(description__icontains=word) | Q(category__name__icontains=word)
            )
        return queryset

    def filter_in_stock(self, queryset, name, value):
        return queryset.filter(stock__gt=0) if value else queryset

    def filter_queryset(self, queryset):
        # The id settles ties, so a product can't repeat or vanish between pages.
        queryset = super().filter_queryset(queryset)
        return queryset.order_by(*(queryset.query.order_by or []), "-id")
