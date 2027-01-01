from django.db.models import Avg
from django.utils.functional import cached_property
from drf_spectacular.utils import extend_schema
from rest_framework import generics, permissions
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from catalog.models import Product

from .models import Review, may_review
from .serializers import ReviewSerializer


class ProductReviewsView(generics.ListAPIView):
    """GET: a product's reviews. POST: write mine, or replace the one I wrote before."""

    serializer_class = ReviewSerializer
    permission_classes = [permissions.IsAuthenticatedOrReadOnly]

    @cached_property
    def product(self):
        return generics.get_object_or_404(Product.objects.visible(), slug=self.kwargs["slug"])

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):  # the API docs ask without a product
            return Review.objects.none()
        return Review.objects.filter(product=self.product).select_related("user")

    def list(self, request, *args, **kwargs):
        response = super().list(request, *args, **kwargs)
        product = self.product
        mine = Review.objects.filter(product=product, user_id=request.user.pk).select_related("user").first()
        average = product.reviews.aggregate(average=Avg("stars"))["average"]
        response.data.update(
            average=average and round(average, 1),
            mine=mine and ReviewSerializer(mine).data,
            can_review=may_review(request.user, product),
        )
        return response

    @extend_schema(responses={200: ReviewSerializer, 201: ReviewSerializer})
    def post(self, request, slug):
        product = self.product
        if not may_review(request.user, product):
            raise PermissionDenied("You can review a product once your order is delivered.")
        serializer = ReviewSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        words = {"comment": "", **serializer.validated_data}
        review, created = Review.objects.update_or_create(product=product, user=request.user, defaults=words)
        return Response(ReviewSerializer(review).data, status=201 if created else 200)


class ReviewView(generics.DestroyAPIView):
    """DELETE: customers remove their own review, admins any."""

    serializer_class = ReviewSerializer

    def get_queryset(self):
        reviews = Review.objects.all()
        return reviews if self.request.user.is_staff else reviews.filter(user_id=self.request.user.pk)
