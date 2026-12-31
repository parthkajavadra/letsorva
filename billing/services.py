"""
Making invoices and credit notes.

Numbers must follow each other without gaps. The counter is locked while a document is saved, so
two invoices made at once wait for each other, and if saving fails the number isn't used up.
"""
import logging
from collections import defaultdict
from decimal import Decimal

from django.conf import settings
from django.db import transaction
from django.utils import timezone

from letsorva.exceptions import Conflict
from orders.models import Order
from orders.states import STATES, state_code

from .gst import financial_year, share_delivery, split_tax, valid_gstin
from .models import Counter, Document, Line

logger = logging.getLogger(__name__)

AMOUNTS = ["taxable", "cgst", "sgst", "igst", "total"]
SHIPPED = [Order.Status.SHIPPED, Order.Status.DELIVERED]


def orders_without_invoice():
    """Shipped orders that should have an invoice but don't, for example because a tax rate was missing."""
    if settings.MULTIPLE_SELLERS:
        return Order.objects.none()
    return Order.objects.filter(status__in=SHIPPED, documents=None)


def _seller():
    if settings.MULTIPLE_SELLERS:
        raise Conflict("With several sellers, each seller makes their own invoices.")
    store = settings.STORE
    if not (store["legal_name"] and store["address"]):
        raise Conflict("An invoice needs your business name and address. Set STORE_LEGAL_NAME and STORE_ADDRESS in .env, then restart.")
    if store["gstin"] and not valid_gstin(store["gstin"]):
        raise Conflict("STORE_GSTIN in .env isn't a valid GST number. Check it, then restart.")
    return store


def _lines(order, registered, interstate):
    """Every line of the invoice. Prices already include tax, so the total is what the customer paid."""
    lines, goods, codes = [], defaultdict(Decimal), {}

    def add(description, hsn, quantity, rate, price):
        taxable, cgst, sgst, igst = split_tax(price, rate or Decimal(0), interstate)
        lines.append(Line(description=description, hsn=hsn, quantity=quantity, rate=rate,
                          taxable=taxable, cgst=cgst, sgst=sgst, igst=igst, total=price))

    for item in order.items.select_related("product"):
        # The product as it is now, so a corrected rate is used. The order's own copy if it was deleted.
        source = item.product if item.product and item.product.gst_rate is not None else item
        rate = source.gst_rate if registered else None
        if registered and rate is None:
            raise Conflict(f"Set the GST rate of {item.product_name} first (Products).")
        hsn = source.hsn_code or item.hsn_code
        add(item.product_name, hsn, item.quantity, rate, item.line_total)
        goods[rate] += item.line_total
        codes.setdefault(rate, hsn)

    if order.shipping:
        for rate, charge in share_delivery(order.shipping, goods).items():
            add("Delivery", codes[rate], None, rate, charge)
    return lines


def _save(kind, prefix, lines, **details):
    """Takes the next number and saves the document. Call inside a transaction."""
    year = financial_year(timezone.localdate())
    Counter.objects.get_or_create(kind=kind, year=year)
    counter = Counter.objects.select_for_update().get(kind=kind, year=year)
    counter.last += 1
    counter.save()
    document = Document.objects.create(
        kind=kind, number=f"{prefix}/{year}/{counter.last:05}",
        issued_at=timezone.now(),  # read after waiting for the lock, so dates follow the numbers
        **{name: sum(getattr(line, name) for line in lines) for name in AMOUNTS}, **details,
    )
    for line in lines:
        line.pk, line.document = None, document
        line._state.adding = True
    Line.objects.bulk_create(lines)
    return document


@transaction.atomic
def make_invoice(order):
    """Returns the order's invoice, and makes it if there is none yet."""
    order = Order.objects.select_for_update().get(pk=order.pk)
    invoice = order.documents.filter(kind=Document.Kind.INVOICE).first()
    if invoice:
        return invoice
    if order.status not in [Order.Status.PAID, *SHIPPED]:
        raise Conflict(f"An order that is {order.status} doesn't get an invoice.")

    store = _seller()
    code = state_code(order.state)
    registered = bool(store["gstin"])
    if registered and code is None:
        raise Conflict(f"“{order.state}” isn't a state GST knows, so the tax can't be worked out.")
    return _save(
        Document.Kind.INVOICE, "INV", _lines(order, registered, interstate=registered and store["gstin"][:2] != code),
        order=order, seller_name=store["legal_name"], seller_address=store["address"], seller_gstin=store["gstin"],
        buyer_name=order.full_name, buyer_address=f"{order.address}\n{order.city} {order.pincode}",
        state_code=code or "", state=STATES.get(code, order.state),
    )


def invoice_when_shipped(order):
    """The law wants the invoice when the goods leave. A missing detail must not stop the parcel, so it is only noted."""
    try:
        with transaction.atomic():
            make_invoice(order)
    except Conflict as error:
        logger.warning("No invoice for %s: %s", order.number, error.detail)


def take_back_invoice(order):
    """
    For a cancelled or returned order: a credit note for the whole invoice. Without an invoice
    there is nothing to take back. Call inside a transaction, with the order locked.
    """
    invoice = order.documents.filter(kind=Document.Kind.INVOICE).first()
    if invoice is None or order.documents.filter(kind=Document.Kind.CREDIT_NOTE).exists():
        return
    same = ["order", "seller_name", "seller_address", "seller_gstin", "buyer_name", "buyer_address", "state_code", "state"]
    _save(Document.Kind.CREDIT_NOTE, "CN", list(invoice.lines.all()), invoice=invoice, **{name: getattr(invoice, name) for name in same})
