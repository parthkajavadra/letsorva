"""Invoices, credit notes and the GST report. The rules are in billing/."""
import csv

from django.conf import settings
from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.http import urlencode
from django.views.decorators.http import require_POST
from rest_framework.exceptions import APIException

from billing import reports as tax
from billing.models import Document
from billing.services import make_invoice
from orders.models import Order
from web.models import current_store

from .access import staff_only
from .reports import PERIODS, read_period

COPIES = ["Original for recipient", "Duplicate for transporter", "Triplicate for supplier"]


def _print(request, documents):
    copies = COPIES if request.GET.get("copies") == "3" else COPIES[:1]
    return render(request, "billing/document.html", {"title": "Print", "documents": documents, "copies": copies})


@staff_only("orders.view_order")
def print_document(request, pk):
    return _print(request, [get_object_or_404(Document.objects.select_related("order", "invoice"), pk=pk)])


@staff_only("orders.view_order")
def print_invoices(request):
    """The invoices of ?order=…&order=…. Asks first if some have to be made, because a number can't be given back."""
    numbers = request.GET.getlist("order")[:100]
    found = Document.objects.filter(kind=Document.Kind.INVOICE, order__number__in=numbers)
    missing = Order.objects.filter(number__in=numbers).exclude(documents__kind=Document.Kind.INVOICE).order_by("id")
    if missing:
        return render(request, "panel/make_invoices.html", {"title": "Make invoices", "missing": missing, "numbers": numbers})
    if not found:
        messages.error(request, "Choose at least one order.")
        return redirect("panel-orders")
    return _print(request, found.select_related("order").prefetch_related("lines").order_by("id"))


@require_POST
@staff_only("orders.change_order")
def make_invoices(request):
    numbers = request.POST.getlist("order")[:100]
    failed = False
    for order in Order.objects.filter(number__in=numbers).order_by("id"):
        try:
            make_invoice(order)
        except APIException as error:
            failed = True
            messages.error(request, f"{order.number}: {error.detail}")
    if len(numbers) == 1:
        if not failed:
            messages.success(request, "Invoice made.")
        return redirect("panel-order", numbers[0])
    if failed or not numbers:
        return redirect("panel-orders")
    return redirect(f"{reverse('panel-invoices')}?{urlencode({'order': numbers}, doseq=True)}")


# --- GST report ------------------------------------------------------------
def _period(request):
    # Returns are filed for the month before, so that is the usual choice.
    asked = "period" in request.GET or "from" in request.GET
    return read_period(request.GET if asked else {"period": "last-month"})


@staff_only("orders.view_order")
def gst_report(request):
    first, last, period = _period(request)
    return render(request, "panel/gst.html", {
        "title": "GST report", "first": first, "last": last, "period": period, "periods": PERIODS.items(),
        "report": tax.tax_report(first, last), "registered": bool(current_store()["gstin"]),
    })


@staff_only("orders.view_order")
def gst_download(request):
    from .views import _cell

    first, last, _ = _period(request)
    response = HttpResponse(content_type="text/csv; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="letsorva-gst-{first}-to-{last}.csv"'
    response.write("\ufeff")
    writer = csv.writer(response)
    writer.writerow(["Document", "Number", "Date", "For invoice", "Order", "Customer", "State", "State code", "Item", "HSN", "Quantity",
                     "GST rate %", "Taxable value", "CGST", "SGST/UTGST", "IGST", "Total"])
    for line in tax.lines_between(first, last).select_related("document__order", "document__invoice").order_by("document_id", "id"):
        doc = line.document
        sign = -1 if doc.is_credit_note else 1
        words = [doc.title if not doc.is_credit_note else "Credit note", doc.number, timezone.localtime(doc.issued_at).strftime("%Y-%m-%d"),
                 doc.invoice.number if doc.invoice else "", doc.order.number, doc.buyer_name, doc.state, doc.state_code, line.description, line.hsn]
        quantity = "" if line.quantity is None else sign * line.quantity
        # The numbers are ours, so a minus sign there is not a formula. "+ 0" turns -0.00 into 0.00.
        writer.writerow([*map(_cell, words), quantity, "" if line.rate is None else line.rate,
                         *(sign * getattr(line, name) + 0 for name in tax.AMOUNTS)])
    return response
