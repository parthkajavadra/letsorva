from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand, CommandError
from django.utils.text import slugify

from accounts.models import User
from catalog.models import Category, Product

IMAGES = Path(__file__).resolve().parents[2] / "demo_images"
DEMO_PASSWORD = "letsorva-demo-123"

USERS = [  # email, name, role, admin?
    ("admin@letsorva.test", "Store Admin", User.Role.CUSTOMER, True),
    ("asha@letsorva.test", "Asha Crafts", User.Role.SELLER, False),
    ("ravi@letsorva.test", "Ravi Electronics", User.Role.SELLER, False),
    ("customer@letsorva.test", "Meera Shah", User.Role.CUSTOMER, False),
]

PRODUCTS = {  # category: (seller, [(name, price, stock, description)])
    "Home": ("asha@letsorva.test", [
        ("Handwoven cotton throw", 1899, 14, "A soft, medium-weight throw woven on a handloom."),
        ("Brass table lamp", 3450, 6, "Solid brass base with a linen shade."),
        ("Terracotta planter", 649, 30, "Unglazed 8-inch planter with a drainage hole."),
        ("Block-print cushion cover", 499, 40, "16 x 16 inch cotton cover, printed by hand."),
        ("Jute floor rug", 2799, 8, "Braided natural jute, 4 x 6 feet."),
        ("Cane storage basket", 1150, 0, "Lidded basket for blankets or laundry."),
    ]),
    "Kitchen": ("asha@letsorva.test", [
        ("Cast iron tawa", 1299, 18, "Pre-seasoned 26 cm tawa for rotis and dosas."),
        ("Stoneware mug set", 999, 25, "Four 300 ml mugs with a reactive glaze."),
        ("Masala dabba", 1475, 12, "Stainless steel spice box with seven bowls."),
        ("Copper water bottle", 899, 35, "One-litre bottle with a leak-proof cap."),
        ("Acacia serving board", 1099, 16, "Oiled hardwood board with a handle."),
        ("Glass storage jars", 749, 22, "Set of three airtight jars."),
    ]),
    "Electronics": ("ravi@letsorva.test", [
        ("Wireless earbuds", 2499, 45, "Up to 28 hours of playback with the case."),
        ("Mechanical keyboard", 4999, 10, "75% layout with hot-swappable switches."),
        ("Portable speaker", 1799, 20, "Water-resistant speaker with 12-hour battery life."),
        ("65W USB-C charger", 1999, 50, "Three ports; charges a laptop and phone together."),
        ("Smart desk lamp", 2299, 3, "Adjustable brightness and colour temperature."),
        ("Webcam 1080p", 2899, 9, "Autofocus, with a built-in privacy cover."),
    ]),
    "Stationery": ("ravi@letsorva.test", [
        ("Dotted notebook", 349, 80, "160 pages of 100 gsm paper, lies flat."),
        ("Brass fountain pen", 1599, 11, "Medium nib, with a refillable converter."),
        ("Desk organiser", 899, 17, "Five compartments in powder-coated steel."),
        ("Gel pen set", 249, 100, "Ten 0.5 mm pens in assorted colours."),
        ("Weekly desk planner", 299, 60, "52 tear-off sheets, undated."),
        ("Canvas pencil roll", 449, 24, "Holds 24 pencils and rolls up to carry."),
    ]),
}


class Command(BaseCommand):
    help = "Adds demo users and products. Safe to run again: existing rows are kept as they are."

    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError("Refusing to run: demo accounts have a public password (DEBUG is off).")

        for email, name, role, is_admin in USERS:
            if not User.objects.filter(email=email).exists():
                User.objects.create_user(email, DEMO_PASSWORD, name=name, role=role, seller_approved=role == User.Role.SELLER, is_staff=is_admin, is_superuser=is_admin)

        for category_name, (seller_email, products) in PRODUCTS.items():
            category, _ = Category.objects.get_or_create(slug=slugify(category_name), defaults={"name": category_name})
            seller = User.objects.get(email=seller_email)
            for name, price, stock, description in products:
                product, _ = Product.objects.get_or_create(
                    seller=seller, name=name,
                    defaults={"category": category, "price": price, "stock": stock, "description": description},
                )
                if not product.image:
                    photo = IMAGES / f"{slugify(name)}.webp"
                    product.image.save(photo.name, ContentFile(photo.read_bytes()))
        self.stdout.write(f"Ready: {User.objects.count()} users, {Product.objects.count()} products.")
