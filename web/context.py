from django.conf import settings
from django.utils.functional import SimpleLazyObject

from catalog.models import Category

from .models import current_store


def store(request):
    """Available in every template."""
    return {
        "store": SimpleLazyObject(current_store),
        "site_url": settings.SITE_URL,
        "multiple_sellers": settings.MULTIPLE_SELLERS,
        "return_days": settings.RETURN_DAYS,
        "shipping_fee": settings.SHIPPING_FEE,
        "free_shipping_from": settings.FREE_SHIPPING_FROM,
        "nav_categories": Category.objects.all()[:8],  # only queried if a template uses it
    }
