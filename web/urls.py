from django.contrib.auth import views as auth_views
from django.contrib.sitemaps import GenericSitemap
from django.contrib.sitemaps.views import sitemap
from django.urls import path

from catalog.models import Product
from orders.states import NAMES as STATE_NAMES

from . import views
from .views import info, page

products = GenericSitemap({"queryset": Product.objects.visible().order_by("pk"), "date_field": "updated_at"})

urlpatterns = [
    path("", views.home, name="home"),
    path("shop/", page("shop", "Shop"), name="shop"),
    path("products/<slug:slug>/", views.product, name="product-page"),
    path("cart/", page("cart", "Your cart", private=True), name="cart-page"),
    path("checkout/", page("checkout", "Checkout", private=True, states="|".join(STATE_NAMES)), name="checkout-page"),
    path("orders/", page("orders", "Your orders", private=True), name="orders-page"),
    path("orders/<str:number>/", page("order", "Order", private=True), name="order-page"),
    path("seller/", views.seller_desk, name="seller-page"),
    # Accounts
    path("login/", page("login", "Sign in"), name="login-page"),
    path("register/", page("register", "Create account"), name="register-page"),
    path("account/", page("account", "Your account", private=True), name="account-page"),
    path("forgot-password/", page("forgot", "Reset your password"), name="forgot-page"),
    path(
        "reset-password/<uidb64>/<token>/",
        auth_views.PasswordResetConfirmView.as_view(
            template_name="web/reset_password.html", success_url="/login/?reset=1", extra_context={"title": "Choose a new password"}
        ),
        name="password_reset_confirm",
    ),
    # Information
    path("contact/", info("contact", "Contact us"), name="contact"),
    path("delivery/", info("delivery", "Delivery"), name="delivery"),
    path("returns/", info("returns", "Returns and refunds"), name="returns"),
    path("privacy/", info("privacy", "Privacy policy"), name="privacy"),
    path("terms/", info("terms", "Terms of use"), name="terms"),
    # For machines
    path("health/", views.health),
    path("robots.txt", views.robots),
    path("sitemap.xml", sitemap, {"sitemaps": {"products": products}}),
]
