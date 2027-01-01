from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from web.views import admin_login

admin.site.site_header = admin.site.site_title = "Letsorva"
admin.site.login = admin_login
admin.site.index_template = "admin/home.html"  # adds the "New orders to ship" count

urlpatterns = [
    path("admin/", admin.site.urls),
    # The REST API (JSON)
    path("api/auth/", include("accounts.urls")),
    path("api/", include("catalog.urls")),
    path("api/", include("reviews.urls")),
    path("api/cart/", include("cart.urls")),
    path("api/orders/", include("orders.urls")),
    path("api/payments/", include("payments.urls")),
    path("api/parcels/", include("shipping.urls")),
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="api-docs"),
    # The owner's panel, and customers' help requests
    path("manage/", include("panel.urls")),
    path("help/", include("support.urls")),
    path("orders/", include("billing.urls")),
    # The website (HTML pages that call the API)
    path("", include("web.urls")),
]
if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
