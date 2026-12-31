from rest_framework.routers import SimpleRouter

from . import api

# The router writes the URL patterns for each ViewSet, e.g. products/ and products/<slug>/.
router = SimpleRouter()
router.register("products", api.ProductViewSet, basename="product")
router.register("categories", api.CategoryViewSet, basename="category")
urlpatterns = router.urls
