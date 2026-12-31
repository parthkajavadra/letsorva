from rest_framework import serializers

from .images import prepare_photo
from .models import Category, Product


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug"]


class OptionalBooleanField(serializers.BooleanField):
    """In a form upload, DRF reads a missing checkbox as "off". Here, missing means "not sent"."""

    default_empty_html = serializers.empty


class ProductSerializer(serializers.ModelSerializer):
    is_active = OptionalBooleanField(required=False)
    category_name = serializers.CharField(source="category.name", read_only=True)
    category_slug = serializers.CharField(source="category.slug", read_only=True)
    seller_name = serializers.CharField(source="seller.name", read_only=True)

    class Meta:
        model = Product
        fields = [
            "id", "name", "slug", "description", "price", "stock", "image", "is_active",
            "category", "category_name", "category_slug", "seller_name", "created_at",
        ]
        read_only_fields = ["slug", "created_at"]

    def validate_image(self, image):
        if image and image.size > 5 * 1024 * 1024:
            raise serializers.ValidationError("Images can be up to 5 MB.")
        return prepare_photo(image) if image else image
