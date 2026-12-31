"""What the customer sees: the documents of their own orders."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import Document


@login_required
def my_document(request, number, kind):
    documents = Document.objects.filter(order__user=request.user).select_related("order", "invoice").prefetch_related("lines")
    return render(request, "billing/document.html", {
        "title": "Invoice", "documents": [get_object_or_404(documents, order__number=number, kind=kind)], "copies": ["Original for recipient"],
    })
