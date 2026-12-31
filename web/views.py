"""
The website's pages. Most views return an almost empty HTML page; the JavaScript file with the
same name (static/web/pages/) then loads the data from the REST API and draws it.

The home and policy pages are complete HTML from the start, so they appear at once and search
engines can read them.
"""
from django.conf import settings
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.http import Http404, HttpResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import ensure_csrf_cookie

from catalog.models import Category, Product


def draw(request, name, title, url_values=None, **extra):
    context = {"script": f"web/pages/{name}.js", "title": title, "url_values": url_values or {}, **extra}
    return render(request, "web/page.html", context)


def page(name, title, private=False, **fixed):
    def view(request, **url_values):
        # url_values (such as an order number) and fixed values reach the JavaScript as data-* attributes.
        return draw(request, name, title, {**fixed, **url_values})

    view = ensure_csrf_cookie(view)  # JavaScript needs this cookie to send POST requests
    return login_required(view) if private else view


def info(name, title):
    """A plain text page from templates/web/info/."""
    return lambda request: render(request, f"web/info/{name}.html", {"title": title})


@ensure_csrf_cookie
def home(request):
    products = Product.objects.visible().select_related("category")
    in_stock = products.filter(stock__gt=0)
    categories, hero = [], []
    for category in Category.objects.all()[:4]:
        sample = products.filter(category=category).exclude(image="").first()
        if sample:
            categories.append({"category": category, "sample": sample})
            hero.append(in_stock.filter(category=category).exclude(image="").last())
    return render(request, "web/home.html", {
        "hero": [item for item in hero if item][:3],
        "categories": categories,
        "newest": in_stock[:8],
    })


@ensure_csrf_cookie
def product(request, slug):
    item = Product.objects.select_related("seller").filter(slug=slug).first()
    user = request.user
    if item is None or not (item.can_be_bought or user.is_staff or user.pk == item.seller_id):
        raise Http404
    # The title, description and picture are for search engines and shared links.
    return draw(request, "product", item.name, {"slug": slug}, description=item.description[:160], share_image=item.image)


def seller_desk(request):
    if not settings.MULTIPLE_SELLERS:
        raise Http404
    return page("seller", "Seller desk", private=True)(request)


def admin_login(request):
    """The admin uses the store's own login, which limits password guessing."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.GET.get("next") or "/admin/", "/login/")
    if not request.user.is_staff:
        raise PermissionDenied
    return redirect("/admin/")


def health(request):
    """For uptime monitors: answers OK only if the database works too."""
    connection.ensure_connection()
    return HttpResponse("OK", content_type="text/plain")


def robots(request):
    lines = ["User-agent: *", "Disallow: /admin/", "Disallow: /manage/", "Disallow: /api/", "Disallow: /cart/", "Disallow: /checkout/",
             "Disallow: /orders/", "Disallow: /help/", f"Sitemap: {settings.SITE_URL}/sitemap.xml"]
    return HttpResponse("\n".join(lines), content_type="text/plain")
