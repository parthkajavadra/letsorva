"""
The owner's panel at /manage/. These pages are complete HTML from the server.

The panel has no order rules of its own: buttons call orders/services.py, payments/services.py and
support/services.py, the same functions the website and the Django admin use.
"""
import csv

from django.conf import settings
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Exists, OuterRef, ProtectedError, Q, Subquery
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST
from rest_framework.exceptions import APIException

from billing.services import orders_without_invoice
from catalog.models import Category, Product
from orders import services as order_services
from orders.models import Order
from payments.models import Payment
from payments.services import send_refund
from shipping.models import Shipment
from support import services as support_services
from support.forms import ReplyForm
from support.models import HelpRequest
from web.models import current_store

from . import reports
from .access import staff_only
from .couriers import courier_details
from .forms import CategoryForm, ProductForm, ShipForm


def paginate(request, rows, size=25):
    return Paginator(rows, size).get_page(request.GET.get("page"))


IN_TRANSIT = [Order.Status.PAID, Order.Status.SHIPPED]


def courier_problems():
    return Shipment.objects.filter(state=Shipment.State.BOOKED, status_id__in=Shipment.PROBLEMS, order__status__in=IN_TRANSIT)


def products_without_rate():
    """Without a GST rate a product can't be on an invoice. Only matters once the shop has a GST number."""
    return Product.objects.filter(is_active=True, gst_rate=None) if current_store()["gstin"] else Product.objects.none()


# --- Dashboard -------------------------------------------------------------
@staff_only("orders.view_order")
def dashboard(request):
    first, last, _ = reports.read_period({"period": "30"})
    today, *_ = reports.read_period({"period": "today"})
    week, *_ = reports.read_period({"period": "7"})
    to_ship = Order.objects.filter(status=Order.Status.PAID)
    return render(request, "panel/dashboard.html", {
        "title": "Dashboard",
        "to_ship_count": to_ship.count(),
        "to_ship": to_ship.order_by("id")[:8],  # the longest waiting first
        "refunds_due": Payment.objects.filter(status=Payment.Status.REFUND_DUE).count(),
        "complaints": HelpRequest.objects.filter(status=HelpRequest.Status.WAITING).count(),
        "courier_problems": courier_problems().count(),
        "no_invoice": orders_without_invoice().count(),
        "no_rate": products_without_rate().count(),
        "low_stock_count": Product.objects.filter(is_active=True, stock__lte=settings.LOW_STOCK).count(),
        "low_stock": Product.objects.filter(is_active=True, stock__lte=settings.LOW_STOCK).order_by("stock", "name")[:8],
        "sales": [("Today", reports.summary(today, last)), ("Last 7 days", reports.summary(week, last)),
                  ("Last 30 days", reports.summary(first, last))],
        "chart": reports.sales_over_time(first, last),
    })


# --- Orders ----------------------------------------------------------------
@staff_only("orders.view_order")
def orders(request):
    status, search = request.GET.get("status", ""), request.GET.get("q", "").strip()
    booked = Shipment.objects.filter(order=OuterRef("pk"), state=Shipment.State.BOOKED)
    found = Order.objects.select_related("payment").annotate(
        lines=Count("items"), booked=Exists(booked), delivery=Subquery(booked.values("status_text")[:1]),
        problem=Exists(booked.filter(status_id__in=Shipment.PROBLEMS)),
    ).order_by("-id")
    if search:
        found = found.filter(
            Q(number__icontains=search) | Q(full_name__icontains=search) | Q(phone__icontains=search)
            | Q(user__email__icontains=search) | Q(tracking_number__icontains=search)
        )
    if status == "refund_due":
        found = found.filter(payment__status=Payment.Status.REFUND_DUE)
    elif status == "problem":
        found = found.filter(problem=True, status__in=IN_TRANSIT)
    elif status == "no_invoice":
        found = found.filter(pk__in=orders_without_invoice())
    elif status in Order.Status.values:
        found = found.filter(status=status)

    counts = dict(Order.objects.order_by().values_list("status").annotate(n=Count("pk")))
    tabs = [("", "All", sum(counts.values()))]
    tabs += [(value, "To ship" if value == Order.Status.PAID else label, counts.get(value, 0)) for value, label in Order.Status.choices]
    tabs.append(("refund_due", "Refund due", Payment.objects.filter(status=Payment.Status.REFUND_DUE).count()))
    if problems := courier_problems().count():
        tabs.append(("problem", "Courier problem", problems))
    if no_invoice := orders_without_invoice().count():
        tabs.append(("no_invoice", "No invoice", no_invoice))
    return render(request, "panel/orders.html", {
        "title": "Orders", "page": paginate(request, found), "tabs": tabs, "status": status, "q": search,
        "official_labels": bool(settings.SHIPROCKET_EMAIL),
    })


@staff_only("orders.view_order")
def order(request, number):
    item = get_object_or_404(Order.objects.select_related("user", "payment"), number=number)
    return render(request, "panel/order.html", {
        "title": f"Order {number}", "order": item, "payment": getattr(item, "payment", None),
        "ship_form": ShipForm(initial={"courier": item.courier, "tracking_number": item.tracking_number}),
        "documents": item.documents.order_by("id"), "can_invoice": not settings.MULTIPLE_SELLERS and item.status in ("paid", "shipped", "delivered"),
        **courier_details(request, item),
    })


ORDER_ACTIONS = {
    "handed": (lambda order: order_services.advance_order(order, Order.Status.SHIPPED), "Marked as shipped. The customer has been emailed."),
    "deliver": (lambda order: order_services.advance_order(order, Order.Status.DELIVERED), "Marked as delivered."),
    "cancel": (order_services.cancel_order, "Order cancelled and stock put back."),
    "return": (order_services.return_order, "Marked as returned. Add the items back to stock if you can sell them again."),
}


@require_POST
@staff_only("orders.change_order")
def order_action(request, number):
    item = get_object_or_404(Order, number=number)
    action = request.POST.get("action")
    try:
        if action in ("ship", "tracking"):
            form = ShipForm(request.POST)
            if not form.is_valid():
                messages.error(request, "Enter the courier's name.")
            elif action == "ship":
                order_services.ship_order(item, **form.cleaned_data)
                messages.success(request, "Marked as shipped. The customer has been emailed.")
            else:
                # Not for couriers booked here: their details come from the booking.
                Order.objects.filter(pk=item.pk, status=Order.Status.SHIPPED).exclude(shipments__state=Shipment.State.BOOKED).update(**form.cleaned_data)
                messages.success(request, "Courier details saved.")
        elif action in ORDER_ACTIONS:
            change, message = ORDER_ACTIONS[action]
            change(item)
            messages.success(request, message)
    except APIException as error:
        messages.error(request, error.detail)
    return redirect("panel-order", number)


@require_POST
@staff_only("payments.change_payment")
def refund(request, number):
    payment = get_object_or_404(Payment.objects.select_related("order__user"), order__number=number)
    try:
        send_refund(payment)
        messages.success(request, "Refund sent. The customer has been emailed.")
    except APIException as error:
        messages.error(request, error.detail)
    return redirect("panel-order", number)


@staff_only("orders.view_order")
def print_page(request, kind):
    """Shipping labels or packing slips for the orders chosen with ?order=…&order=…"""
    ready = [Order.Status.PAID, Order.Status.SHIPPED]
    chosen = Order.objects.filter(number__in=request.GET.getlist("order")[:100], status__in=ready).order_by("id").prefetch_related("items")
    if not chosen:
        messages.error(request, "Choose at least one order that is paid or shipped.")
        return redirect("panel-orders")
    if kind == "labels":
        booked = chosen.filter(shipments__state=Shipment.State.BOOKED, shipments__provider="shiprocket").first()
        if booked:  # ours has no barcode, so the courier couldn't scan it
            messages.error(request, f"{booked.number} has a courier booked, so it needs the courier's own label. Tick only booked orders and choose “Print courier labels”.")
            return redirect("panel-orders")
    return render(request, f"panel/print_{kind}.html", {"title": "Print", "orders": chosen})


# --- Products --------------------------------------------------------------
@staff_only("catalog.view_product")
def products(request):
    show, search = request.GET.get("show", ""), request.GET.get("q", "").strip()
    found = Product.objects.select_related("category")
    if search:
        found = found.filter(Q(name__icontains=search) | Q(category__name__icontains=search))
    if show == "low":
        found = found.filter(is_active=True, stock__lte=settings.LOW_STOCK).order_by("stock", "name")
    elif show == "no-gst":
        found = found.filter(pk__in=products_without_rate())
    elif show == "hidden":
        found = found.filter(is_active=False)
    return render(request, "panel/products.html", {
        "title": "Products", "page": paginate(request, found), "show": show, "q": search, "low": settings.LOW_STOCK,
        "tabs": [("", "All"), ("low", "Running low"), ("hidden", "Hidden")] + ([("no-gst", "No GST rate")] if products_without_rate().exists() else []),
    })


def _product_form(request, product):
    form = ProductForm(request.POST or None, request.FILES or None, instance=product)
    if request.method == "POST" and form.is_valid():
        saved = form.save()
        messages.success(request, f"{saved.name} saved.")
        return redirect("panel-products")
    return render(request, "panel/product_form.html", {
        "title": "Edit product" if product.pk else "Add a product", "form": form, "product": product,
        "no_categories": not Category.objects.exists(),
    })


@staff_only("catalog.add_product")
def product_new(request):
    return _product_form(request, Product(seller=request.user))


@staff_only("catalog.change_product")
def product_edit(request, pk):
    return _product_form(request, get_object_or_404(Product, pk=pk))


@require_POST
@staff_only("catalog.delete_product")
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    product.delete()  # past orders keep their own copy of the name and price
    messages.success(request, f"{product.name} deleted.")
    return redirect("panel-products")


@staff_only("catalog.change_category")
def categories(request, pk=None):
    category = get_object_or_404(Category, pk=pk) if pk else None
    if category and "delete" in request.POST:
        try:
            category.delete()
            messages.success(request, f"{category.name} deleted.")
        except ProtectedError:
            messages.error(request, "Move or delete this category's products first.")
        return redirect("panel-categories")
    form = CategoryForm(request.POST or None, instance=category)
    if request.method == "POST" and form.is_valid():
        messages.success(request, f"{form.save().name} saved.")
        return redirect("panel-categories")
    return render(request, "panel/categories.html", {
        "title": "Categories", "form": form, "editing": category, "categories": Category.objects.annotate(count=Count("products")),
    })


# --- Complaints ------------------------------------------------------------
@staff_only("support.view_helprequest")
def complaints(request):
    status = request.GET.get("status", HelpRequest.Status.WAITING)
    found = HelpRequest.objects.select_related("order")
    if status in HelpRequest.Status.values:
        found = found.filter(status=status)
    counts = dict(HelpRequest.objects.order_by().values_list("status").annotate(n=Count("pk")))
    tabs = [("waiting", "Needs a reply"), ("answered", "Answered"), ("closed", "Closed"), ("all", "All")]
    return render(request, "panel/complaints.html", {
        "title": "Complaints", "page": paginate(request, found), "status": status,
        "tabs": [(value, label, counts.get(value, 0) if value != "all" else sum(counts.values())) for value, label in tabs],
    })


@staff_only("support.change_helprequest")
def complaint(request, pk):
    item = get_object_or_404(HelpRequest.objects.select_related("order__user"), pk=pk)
    if "close" in request.POST:
        support_services.close(item)
        messages.success(request, "Complaint closed.")
        return redirect("panel-complaints")
    form = ReplyForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        support_services.shop_reply(item, request.user, form.cleaned_data["text"])
        messages.success(request, "Reply sent. The customer has been emailed.")
        return redirect("panel-complaint", pk)
    return render(request, "panel/complaint.html", {"title": f"Complaint {pk}", "help_request": item, "form": form})


# --- Reports ---------------------------------------------------------------
@staff_only("orders.view_order")
def sales_report(request):
    first, last, period = reports.read_period(request.GET)
    return render(request, "panel/reports.html", {
        "title": "Sales report", "first": first, "last": last, "period": period, "periods": reports.PERIODS.items(),
        "numbers": reports.summary(first, last), "chart": reports.sales_over_time(first, last),
        "best": reports.best_products(first, last)[:20],
    })


def _cell(value):
    """Customers type some of these values. A leading = + - @ would make Excel run them as a formula."""
    text = str(value)
    return "'" + text if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


@staff_only("orders.view_order")
def sales_download(request):
    first, last, _ = reports.read_period(request.GET)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="letsorva-orders-{first}-to-{last}.csv"'
    response.write("\ufeff")  # tells Excel the file is UTF-8, so ₹ and Indian languages display correctly
    writer = csv.writer(response)
    writer.writerow(["Order", "Date", "Status", "Payment", "Customer", "Email", "Phone", "City", "State", "PIN code",
                     "Items", "Products", "Delivery", "Total", "Courier", "Tracking number"])
    found = reports.orders_between(first, last).select_related("user", "payment").prefetch_related("items").order_by("id")
    for order in found:
        payment = getattr(order, "payment", None)
        writer.writerow(map(_cell, [
            order.number, timezone.localtime(order.created_at).strftime("%Y-%m-%d %H:%M"), order.get_status_display(),
            payment.get_status_display() if payment else "Not paid", order.full_name, order.user.email, order.phone,
            order.city, order.state, order.pincode, "; ".join(f"{i.quantity} x {i.product_name}" for i in order.items.all()),
            order.subtotal, order.shipping, order.total, order.courier, order.tracking_number,
        ]))
    return response
