from rest_framework import serializers

from .models import Review


class ReviewSerializer(serializers.ModelSerializer):
    author = serializers.SerializerMethodField()

    class Meta:
        model = Review
        fields = ["id", "author", "stars", "comment", "created_at"]
        read_only_fields = ["created_at"]

    def get_author(self, review) -> str:
        """The first name only, because everyone can read this."""
        return (review.user.name.split() or ["Customer"])[0]
