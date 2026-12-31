from django.db import models

from orders.models import Order
from orders.states import STATES

from .gst import UNION_TERRITORIES


class Counter(models.Model):
    """The last number used, for each kind of document and financial year."""

    kind = models.CharField(max_length=12)
    year = models.CharField(max_length=5)
    last = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["kind", "year"], name="one_counter_per_kind_and_year")]


class Document(models.Model):
    """
    An invoice, or a credit note that takes one back. It keeps its own copy of everything on it
    and never changes, whatever happens to the order, the product or the shop's address later.
    """

    class Kind(models.TextChoices):
        INVOICE = "invoice", "Invoice"
        CREDIT_NOTE = "credit_note", "Credit note"

    kind = models.CharField(max_length=12, choices=Kind)
    order = models.ForeignKey(Order, on_delete=models.PROTECT, related_name="documents")
    # For a credit note: the invoice it takes back.
    invoice = models.ForeignKey("self", on_delete=models.PROTECT, null=True, blank=True, related_name="credit_notes")
    number = models.CharField(max_length=16, unique=True)
    issued_at = models.DateTimeField()

    seller_name = models.CharField(max_length=200)
    seller_address = models.TextField()
    seller_gstin = models.CharField("seller's GSTIN", max_length=15, blank=True)
    buyer_name = models.CharField(max_length=120)
    buyer_address = models.TextField()
    # Where the parcel goes. This decides between CGST + SGST and IGST.
    state_code = models.CharField(max_length=2, blank=True)
    state = models.CharField(max_length=80)

    taxable = models.DecimalField(max_digits=14, decimal_places=2)
    cgst = models.DecimalField("CGST", max_digits=14, decimal_places=2)
    sgst = models.DecimalField("SGST", max_digits=14, decimal_places=2)
    igst = models.DecimalField("IGST", max_digits=14, decimal_places=2)
    total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["-id"]
        constraints = [models.UniqueConstraint(fields=["order", "kind"], name="one_document_of_each_kind_per_order")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise TypeError("Invoices and credit notes can't be changed.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise TypeError("Invoices and credit notes can't be deleted.")

    @property
    def is_credit_note(self):
        return self.kind == self.Kind.CREDIT_NOTE

    @property
    def interstate(self):
        return bool(self.seller_gstin) and self.seller_gstin[:2] != self.state_code

    @property
    def seller_state(self):
        return STATES.get(self.seller_gstin[:2], "")

    @property
    def state_tax_name(self):
        return "UTGST" if self.state_code in UNION_TERRITORIES else "SGST"

    @property
    def title(self):
        """The name the law gives to this document."""
        if self.is_credit_note:
            return "Credit note"
        if not self.seller_gstin:
            return "Invoice"
        taxed = {bool(line.rate) for line in self.lines.all()}
        if taxed == {False}:
            return "Bill of supply"
        return "Tax invoice" if taxed == {True} else "Invoice-cum-bill of supply"

    def __str__(self):
        return self.number


class Line(models.Model):
    document = models.ForeignKey(Document, on_delete=models.PROTECT, related_name="lines")
    description = models.CharField(max_length=200)
    hsn = models.CharField("HSN", max_length=8, blank=True)
    # Empty for a delivery charge.
    quantity = models.PositiveIntegerField(null=True, blank=True)
    # Empty when the shop isn't registered for GST.
    rate = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)
    taxable = models.DecimalField(max_digits=14, decimal_places=2)
    cgst = models.DecimalField(max_digits=14, decimal_places=2)
    sgst = models.DecimalField(max_digits=14, decimal_places=2)
    igst = models.DecimalField(max_digits=14, decimal_places=2)
    total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        ordering = ["id"]

    @property
    def half_rate(self):
        return self.rate / 2
