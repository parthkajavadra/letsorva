from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator, RegexValidator
from django.db import models
from django.utils.crypto import get_random_string
from django.utils.text import slugify


class Category(models.Model):
    name = models.CharField(max_length=80, unique=True)
    slug = models.SlugField(max_length=90, unique=True)

    class Meta:
        ordering = ["name"]
        verbose_name_plural = "categories"

    def __str__(self):
        return self.name


class ProductQuerySet(models.QuerySet):
    def visible(self):
        """What shoppers may see and buy."""
        products = self.filter(is_active=True)
        if settings.MULTIPLE_SELLERS:
            products = products.filter(models.Q(seller__seller_approved=True) | models.Q(seller__is_staff=True), seller__is_active=True)
        return products


class Product(models.Model):
    seller = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="products")
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=180, unique=True, editable=False)
    description = models.TextField(blank=True)
    # Decimal, never float: 0.1 + 0.2 isn't exactly 0.3 in floating point.
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(1)])
    stock = models.PositiveIntegerField(default=0)
    image = models.ImageField(upload_to="products/", blank=True)
    # The packed parcel, in grams and centimetres. Used to fill in courier bookings.
    packed_weight = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(100_000)])
    packed_length = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(300)])
    packed_width = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(300)])
    packed_height = models.PositiveIntegerField(null=True, blank=True, validators=[MinValueValidator(1), MaxValueValidator(300)])
    # For GST invoices. The price already includes the tax.
    gst_rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True, validators=[MinValueValidator(0), MaxValueValidator(100)])
    hsn_code = models.CharField(max_length=8, blank=True, validators=[RegexValidator(r"^([0-9]{4}|[0-9]{6}|[0-9]{8})$", "An HSN code has 4, 6 or 8 digits.")])
    is_active = models.BooleanField(default=True, help_text="Hidden products can't be seen or bought.")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = ProductQuerySet.as_manager()

    class Meta:
        ordering = ["-id"]
        indexes = [models.Index(fields=["is_active", "price"])]
        constraints = [
            # The database's own safety net, even if application code has a bug.
            models.CheckConstraint(condition=models.Q(stock__gte=0), name="product_stock_not_negative"),
            models.CheckConstraint(condition=models.Q(price__gt=0), name="product_price_positive"),
        ]

    def save(self, *args, **kwargs):
        if not self.slug:
            # The random ending lets two sellers use the same product name.
            self.slug = f"{slugify(self.name)[:160] or 'product'}-{get_random_string(6).lower()}"
        super().save(*args, **kwargs)

    @property
    def can_be_bought(self):
        """The same rule as visible(), for a product that is already loaded."""
        seller = self.seller
        seller_ok = seller.is_active and (seller.seller_approved or seller.is_staff)
        return self.is_active and (seller_ok or not settings.MULTIPLE_SELLERS)

    def get_absolute_url(self):
        return f"/products/{self.slug}/"

    def __str__(self):
        return self.name
