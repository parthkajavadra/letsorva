"""Project settings. Anything secret or machine-specific comes from .env."""
import os
import sys
from datetime import timedelta
from decimal import Decimal
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")

DEBUG = os.getenv("DEBUG", "0") == "1"
SECRET_KEY = os.getenv("SECRET_KEY", "")
if not SECRET_KEY:
    raise ImproperlyConfigured("Set SECRET_KEY in .env (see README).")
ALLOWED_HOSTS = [h for h in os.getenv("ALLOWED_HOSTS", "").split(",") if h]
# The public address, used in emails, share links and the sitemap.
SITE_URL = os.getenv("SITE_URL", "http://127.0.0.1:8000").rstrip("/")
CSRF_TRUSTED_ORIGINS = [SITE_URL]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.sitemaps",
    # Libraries
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    # Letsorva
    "accounts",
    "catalog",
    "cart",
    "orders",
    "billing",
    "payments",
    "reviews",
    "shipping",
    "support",
    "panel",
    "web",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "letsorva.urls"
WSGI_APPLICATION = "letsorva.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "web.context.store",
            ],
        },
    },
]

DATABASES = {
    "default": dj_database_url.parse(
        os.getenv("DATABASE_URL") or f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
    )
}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    # SQLite has no row locks. IMMEDIATE makes each transaction take the write lock at the
    # start, so two checkouts queue up instead of failing with "database is locked".
    DATABASES["default"]["OPTIONS"] = {"transaction_mode": "IMMEDIATE", "timeout": 20}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Users -----------------------------------------------------------------
AUTH_USER_MODEL = "accounts.User"
LOGIN_URL = "/login/"
PASSWORD_RESET_TIMEOUT = 60 * 60  # reset links work for one hour
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

if "test" in sys.argv[1:2]:
    # Password hashing is slow on purpose. Tests create hundreds of users, so they use a fast one.
    PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]

# --- REST API --------------------------------------------------------------
REST_FRAMEWORK = {
    # The website uses the session cookie. Other clients (mobile app, curl) use a JWT.
    # JWT is listed first so a request without credentials gets 401, not 403.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        "rest_framework.authentication.SessionAuthentication",
    ],
    # Private unless a view says otherwise.
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_PAGINATION_CLASS": "letsorva.pagination.PageNumberPagination",
    "PAGE_SIZE": 12,
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    "DEFAULT_THROTTLE_RATES": {"login": "10/min", "register": "20/hour", "password-reset": "5/hour"},
    # How many proxies sit in front of the app. Without this, visitors could fake their IP
    # address to get around the limits above.
    "NUM_PROXIES": int(os.getenv("NUM_PROXIES", "0")),
}
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(minutes=15),
    "REFRESH_TOKEN_LIFETIME": timedelta(days=7),
    "CHECK_REVOKE_TOKEN": True,  # changing the password signs out every app
}
SPECTACULAR_SETTINGS = {
    "TITLE": "Letsorva API",
    "DESCRIPTION": "Products, cart, orders and payments for the Letsorva store.",
    "VERSION": "1.0.0",
    # Public while developing; admins only once live.
    "SERVE_PERMISSIONS": [f"rest_framework.permissions.{'AllowAny' if DEBUG else 'IsAdminUser'}"],
}

# --- The shop --------------------------------------------------------------
# 0: only the owner sells. 1: other people can also register as sellers, and the admin approves them.
MULTIPLE_SELLERS = os.getenv("MULTIPLE_SELLERS", "0") == "1"
LOW_STOCK = 5  # products with this many or fewer left are listed as running low

# --- Orders and payments ---------------------------------------------------
CURRENCY = "INR"
UNPAID_ORDER_MINUTES = 30
# Delivery: a flat fee, free once the items reach a certain total.
SHIPPING_FEE = Decimal(os.getenv("SHIPPING_FEE", "79"))
FREE_SHIPPING_FROM = Decimal(os.getenv("FREE_SHIPPING_FROM", "999"))
RETURN_DAYS = int(os.getenv("RETURN_DAYS", "7"))
RAZORPAY_KEY_ID = os.getenv("RAZORPAY_KEY_ID", "")
RAZORPAY_KEY_SECRET = os.getenv("RAZORPAY_KEY_SECRET", "")
RAZORPAY_WEBHOOK_SECRET = os.getenv("RAZORPAY_WEBHOOK_SECRET", "")
# Lets anyone "pay" without money, so it must never be on in production.
ALLOW_TEST_GATEWAY = DEBUG

# --- Couriers --------------------------------------------------------------
# The API user made in Shiprocket under Settings, API. Every booking costs real money.
SHIPROCKET_EMAIL = os.getenv("SHIPROCKET_EMAIL", "")
SHIPROCKET_PASSWORD = os.getenv("SHIPROCKET_PASSWORD", "")
SHIPROCKET_PICKUP_LOCATION = os.getenv("SHIPROCKET_PICKUP_LOCATION", "")  # empty: your main pickup address
SHIPROCKET_WEBHOOK_TOKEN = os.getenv("SHIPROCKET_WEBHOOK_TOKEN", "")
# Without an account, a practice courier takes its place. Never in production: no parcel would leave.
ALLOW_TEST_COURIER = DEBUG

# --- Store details, shown on the contact and policy pages ------------------
STORE = {
    "name": "Letsorva",
    "legal_name": os.getenv("STORE_LEGAL_NAME", ""),
    "address": os.getenv("STORE_ADDRESS", ""),
    "email": os.getenv("STORE_EMAIL", ""),
    "phone": os.getenv("STORE_PHONE", ""),
    "gstin": os.getenv("STORE_GSTIN", "").replace(" ", "").upper(),
    "grievance_officer": os.getenv("STORE_GRIEVANCE_OFFICER", ""),
}
# The GST rates offered for products, in percent. Change them here if the law changes.
GST_RATES = ["0", "0.25", "3", "5", "18", "40"]
POLICIES_REVIEWED = os.getenv("POLICIES_REVIEWED", "0") == "1"

# --- Email -----------------------------------------------------------------
# Without a mail server, emails are printed in the terminal.
EMAIL_HOST = os.getenv("EMAIL_HOST", "")
EMAIL_BACKEND = f"django.core.mail.backends.{'smtp' if EMAIL_HOST else 'console'}.EmailBackend"
EMAIL_PORT = int(os.getenv("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.getenv("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.getenv("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = os.getenv("EMAIL_USE_TLS", "1") == "1"  # off only for a local inbox such as Mailpit
EMAIL_TIMEOUT = 10
DEFAULT_FROM_EMAIL = os.getenv("EMAIL_FROM", "Letsorva <no-reply@localhost>")

# --- Language, static files, uploads ---------------------------------------
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Kolkata"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(os.getenv("MEDIA_ROOT") or BASE_DIR / "media")
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"line": {"format": "{asctime} {levelname} {name}: {message}", "style": "{"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "line"}},
    "root": {"handlers": ["console"], "level": "WARNING"},
    "loggers": {"django.request": {"level": "ERROR"}},  # a mistyped password isn't worth a warning
}

if not DEBUG:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")  # serves CSS and JS
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_REDIRECT_EXEMPT = [r"^health/$"]
    SECURE_HSTS_SECONDS = int(os.getenv("HSTS_SECONDS", "3600"))  # raise to 31536000 once HTTPS is proven
    if os.getenv("BEHIND_PROXY", "0") == "1":
        # Only safe when a proxy always sets this header itself, as Caddy does.
        SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    STORAGES = {
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "letsorva.storage.StaticStorage"},
    }
    # Kept in the database, so all server processes share the login limits.
    CACHES = {"default": {"BACKEND": "django.core.cache.backends.db.DatabaseCache", "LOCATION": "cache"}}
