"""The figures an accountant needs for the GST returns. They go by the date on the document, not the order's date."""
from django.db.models import Case, Count, DecimalField, F, IntegerField, Max, Min, Sum, Value, When

from .models import Document, Line

AMOUNTS = ["taxable", "cgst", "sgst", "igst", "total"]
# Credit notes count as minus.
SIGN = Case(When(document__kind=Document.Kind.CREDIT_NOTE, then=Value(-1)), default=Value(1), output_field=IntegerField())


def documents_between(first, last):
    return Document.objects.filter(issued_at__date__gte=first, issued_at__date__lte=last)


def lines_between(first, last):
    return Line.objects.filter(document__in=documents_between(first, last))


def _net():
    money = DecimalField(max_digits=16, decimal_places=2)
    # "net_" because an aggregate can't have the same name as the column it adds up.
    return {f"net_{name}": Sum(F(name) * SIGN, output_field=money) for name in AMOUNTS}


def tax_report(first, last):
    documents, lines = documents_between(first, last), lines_between(first, last)
    total = lines.aggregate(**_net())
    return {
        "total": {name: value or 0 for name, value in total.items()},
        "kinds": [
            {"label": label, **documents.filter(kind=kind).order_by().aggregate(
                count=Count("pk"), first=Min("number"), last=Max("number"), amount=Sum("total"))}
            for kind, label in [(Document.Kind.INVOICE, "Invoices"), (Document.Kind.CREDIT_NOTE, "Credit notes")]
        ],
        "states": lines.values("document__state_code", "document__state", "rate").annotate(**_net()).order_by("document__state", "rate"),
        "codes": lines.values("hsn", "rate").annotate(units=Sum(F("quantity") * SIGN), **_net()).order_by("hsn", "rate"),
    }
